# os_places_client.py (#71)
# Talks to Ordnance Survey's OS Places API, which knows EVERY address in Great Britain
# (Royal Mail and OS address data). We use 3 of its searches:
#   /postcode -> every address on a postcode, so the customer just picks theirs
#   /find     -> the best matching real address for what the customer typed
#   /nearest  -> the nearest real address to a map point ("Use my location")
# Same pattern as postcode_client: a circuit breaker, and a fake http_get in the tests.

import requests

from app.circuit_breaker import CircuitBreaker

BASE_URL = "https://api.os.uk/search/places/v1"
TIMEOUT_SECONDS = 3


# OS Places is down, too slow, the key is missing or wrong, or the breaker is OPEN
class AddressSearchDownError(Exception):
    pass


class OsPlacesClient:
    def __init__(self, breaker: CircuitBreaker, api_key: str, http_get=requests.get):
        self.breaker = breaker
        self.api_key = api_key
        self.http_get = http_get

    # Sends one search to OS and gives back a list of address records (dicts), [] if none.
    # output_srs=EPSG:4326 = give the map point as latitude/longitude (LAT, LNG),
    # the same kind of numbers as postcodes.io.
    def _search(self, method: str, params: dict) -> list[dict]:
        if not self.api_key:
            raise AddressSearchDownError("No OS Places key in .env")
        if not self.breaker.allow_request():
            raise AddressSearchDownError("Address search is down (circuit OPEN)")
        try:
            response = self.http_get(f"{BASE_URL}/{method}",
                                     params={**params, "output_srs": "EPSG:4326",
                                             "key": self.api_key},
                                     timeout=TIMEOUT_SECONDS)
        except requests.RequestException:
            self.breaker.record_failure()
            raise AddressSearchDownError("Address search did not answer")
        if response.status_code == 400:
            self.breaker.record_success()       # OS works; we just asked for something not real
            return []
        if response.status_code != 200:
            self.breaker.record_failure()       # 401 wrong key, 429 too many, 5xx broken
            raise AddressSearchDownError(f"Address search problem: {response.status_code}")
        self.breaker.record_success()
        # Each result looks like {"DPA": {...}}; no "results" key at all = no addresses
        return [result["DPA"] for result in response.json().get("results", [])]

    # "NW10JH" -> every address on that postcode (up to 100, plenty for one postcode)
    def addresses_for_postcode(self, postcode: str) -> list[dict]:
        return self._search("postcode", {"postcode": postcode, "maxresults": 100})

    # "12 camden high street nw1" -> the best 5 matches, best first.
    # Each record has a MATCH score from 0 to 1 (1 = exact).
    def find(self, text: str) -> list[dict]:
        return self._search("find", {"query": text, "maxresults": 5})

    # Map point -> the nearest address within 100 metres.
    # srs=WGS84 = the point we send is latitude,longitude (what the browser gives us).
    def nearest(self, latitude: float, longitude: float) -> list[dict]:
        return self._search("nearest", {"point": f"{latitude},{longitude}",
                                        "srs": "WGS84", "radius": 100})
