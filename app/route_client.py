# route_client.py (#128 live rider map)
# Talks to OpenRouteService (ORS), a free routing service built on OpenStreetMap roads.
# We give it two points (restaurant, customer) and it answers with the SHORTEST CYCLING
# ROUTE along real streets: a list of points to draw as a line on the map, plus the distance.
# Like postcode_client.py, it is a "repository for an outside service": the service layer
# asks it for data and never calls ORS itself. Every call goes through a circuit breaker.
# The API key (ORS_API_KEY in .env) stays on the backend; the browser never sees it.

import requests

from app.circuit_breaker import CircuitBreaker

# "cycling-regular" = the route a bicycle can ride (our riders use e-bikes).
# ORS moved to the HeiGIT host in late 2026: the old api.openrouteservice.org answers
# 410 Gone. Same path after /openrouteservice, same key.
ROUTE_URL = "https://api.heigit.org/openrouteservice/v2/directions/cycling-regular/geojson"
TIMEOUT_SECONDS = 5          # give up on ORS after 5 seconds
METRES_PER_MILE = 1609.344


# ORS is down, too slow, out of free quota, has no key, or the circuit breaker is OPEN
class RouteServiceError(Exception):
    pass


class OpenRouteServiceClient:
    # http_post is passed in so a test can give a fake one (no internet needed).
    # Normally it is requests.post.
    def __init__(self, api_key: str, breaker: CircuitBreaker, http_post=requests.post):
        self.api_key = api_key
        self.breaker = breaker
        self.http_post = http_post

    # start and end are (latitude, longitude).
    # Returns (points, miles): points = [[lat, lng], [lat, lng], ...] along the streets.
    def cycling_route(self, start: tuple[float, float],
                      end: tuple[float, float]) -> tuple[list[list[float]], float]:
        if not self.api_key:
            raise RouteServiceError("No ORS_API_KEY in .env")
        if not self.breaker.allow_request():
            raise RouteServiceError("Route service is down (circuit OPEN)")
        try:
            response = self.http_post(
                ROUTE_URL,
                # ORS wants [longitude, latitude] (x, y), the opposite order to ours
                json={"coordinates": [[start[1], start[0]], [end[1], end[0]]]},
                headers={"Authorization": self.api_key},
                timeout=TIMEOUT_SECONDS)
        except requests.RequestException:
            self.breaker.record_failure()             # no connection or timeout
            raise RouteServiceError("Route service did not answer")
        if response.status_code in (401, 403, 429) or response.status_code >= 500:
            # wrong key, free quota used up (429), or ORS itself broken
            self.breaker.record_failure()
            raise RouteServiceError(f"Route service answered {response.status_code}")
        if response.status_code != 200:
            # e.g. 404 "no route found" (a point far from any road): ORS itself is fine
            self.breaker.record_success()
            raise RouteServiceError(f"No route found ({response.status_code})")
        self.breaker.record_success()
        # The answer is GeoJSON: one "feature" (the route) whose geometry is a LineString
        feature = response.json()["features"][0]
        points = [[lat, lng] for lng, lat in feature["geometry"]["coordinates"]]
        metres = feature["properties"]["summary"]["distance"]
        return points, round(metres / METRES_PER_MILE, 2)
