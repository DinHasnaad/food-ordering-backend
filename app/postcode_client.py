# postcode_client.py
# Talks to postcodes.io, a free UK postcode service (no API key needed).
# It is like a repository, but for an OUTSIDE service instead of our database:
# the service layer asks it for data and never calls postcodes.io itself.
# Every call goes through the circuit breaker, so if postcodes.io is down
# we fail fast with PostcodeServiceDownError instead of hanging.

import requests

from app.circuit_breaker import CircuitBreaker

BASE_URL = "https://api.postcodes.io"
TIMEOUT_SECONDS = 3   # give up on postcodes.io after 3 seconds


# The postcode is not a real UK postcode (postcodes.io answered 404)
class PostcodeNotFoundError(Exception):
    pass


# postcodes.io is down, too slow, or the circuit breaker is OPEN
class PostcodeServiceDownError(Exception):
    pass


class PostcodeClient:
    # http_get is passed in so a test can give a fake one (no internet needed).
    # Normally it is requests.get.
    def __init__(self, breaker: CircuitBreaker, http_get=requests.get):
        self.breaker = breaker
        self.http_get = http_get

    # Private helper (the _ at the start means "only used inside this class"):
    # one GET request to postcodes.io, protected by the circuit breaker.
    # Returns the response, or raises PostcodeServiceDownError.
    def _get(self, path: str, params: dict | None = None):
        if not self.breaker.allow_request():
            raise PostcodeServiceDownError("Postcode search is down (circuit OPEN)")
        try:
            response = self.http_get(f"{BASE_URL}{path}", params=params, timeout=TIMEOUT_SECONDS)
        except requests.RequestException:
            # No connection or timeout: counts as a failure
            self.breaker.record_failure()
            raise PostcodeServiceDownError("Postcode search did not answer")
        if response.status_code >= 500:
            # postcodes.io itself is broken: counts as a failure
            self.breaker.record_failure()
            raise PostcodeServiceDownError("Postcode search is having problems")
        # 200 or 404 both mean postcodes.io is working fine
        self.breaker.record_success()
        return response

    # GET /postcodes/NW18AH -> (latitude, longitude, "NW1 8AH")
    def lookup(self, postcode: str) -> tuple[float, float, str]:
        response = self._get(f"/postcodes/{postcode}")
        if response.status_code == 404:
            raise PostcodeNotFoundError("Postcode not found")
        result = response.json()["result"]
        return result["latitude"], result["longitude"], result["postcode"]

    # GET /postcodes/NW18/autocomplete?limit=10 -> ["NW1 8AA", "NW1 8AB", ...]
    def autocomplete(self, partial: str) -> list[str]:
        response = self._get(f"/postcodes/{partial}/autocomplete", params={"limit": 10})
        if response.status_code == 404:
            return []
        # postcodes.io sends "result": null when nothing matches, so "or []" turns that into an empty list
        return response.json()["result"] or []
