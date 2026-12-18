# test_address_lookup.py (#71)
# Tests the full-address rules (location_service Rules 5-10) and the Ordnance Survey
# client with FAKES: no internet, no OS key, no free-trial lookups used up.

import pytest
import requests

from app.circuit_breaker import CircuitBreaker
from app.os_places_client import AddressSearchDownError, OsPlacesClient
from app.postcode_client import PostcodeNotFoundError
from app.services.location_service import (AddressNotFoundError, LocationService,
                                           NoDoorNumberError)
from tests.test_location import FakePostcodeClient

# Two OS records in OS's own CAPITALS: a numbered house and a flat in a named building.
# MATCH = OS's score for how well the record matches what was typed (1 = exact).
HOUSE = {"BUILDING_NUMBER": "12", "THOROUGHFARE_NAME": "CAMDEN HIGH STREET",
         "POST_TOWN": "LONDON", "POSTCODE": "NW1 0JH", "LAT": 51.5367, "LNG": -0.1406,
         "MATCH": 1.0}
FLAT = {"SUB_BUILDING_NAME": "FLAT 3", "BUILDING_NAME": "ALBERT HOUSE", "BUILDING_NUMBER": "14",
        "THOROUGHFARE_NAME": "CAMDEN HIGH STREET", "POST_TOWN": "LONDON", "POSTCODE": "NW1 0JH",
        "LAT": 51.5368, "LNG": -0.1407, "MATCH": 1.0}


# A fake OS client: "broken" = OS is down, "records" = what every search answers
class FakeOsPlacesClient:
    def __init__(self, records=None, broken=False):
        self.records, self.broken = records or [], broken
        self.asked = []

    def _answer(self, question):
        self.asked.append(question)
        if self.broken:
            raise AddressSearchDownError("OS is down")
        return self.records

    def find(self, text):
        return self._answer(text)

    def nearest(self, latitude, longitude):
        return self._answer((latitude, longitude))

    def addresses_for_postcode(self, postcode):
        return self._answer(postcode)


def service_with(records=None, broken=False):
    return LocationService(FakePostcodeClient(), FakeOsPlacesClient(records, broken))


# Rules 6 + 10: a typed address with a door number -> the exact doorstep, in normal case
def test_good_address_has_door_number_and_point():
    service = service_with([HOUSE])
    address = service.find_address("  12  camden high street nw1 ")
    assert address.address_line == "12 Camden High Street"
    assert (address.city, address.postcode) == ("London", "NW1 0JH")
    assert (address.latitude, address.longitude) == (51.5367, -0.1406)
    assert address.exact is True
    assert service.os_places_client.asked == ["12 camden high street nw1"]   # spaces tidied


# Rule 6: a building name counts as the door, even without a number
def test_building_name_counts_as_door():
    address = service_with([FLAT]).find_address("Flat 3 Albert House Camden High Street")
    assert address.address_line == "Flat 3, Albert House, 14 Camden High Street"


# OS finds nothing -> "We couldn't find that address"
def test_unknown_address_not_found():
    with pytest.raises(AddressNotFoundError):
        service_with([]).find_address("1 Nowhere Lane")


# Rule 7: OS's best guess is too unsure (score below 0.7) -> not found, no wrong doorstep
def test_low_match_score_not_found():
    with pytest.raises(AddressNotFoundError):
        service_with([{**HOUSE, "MATCH": 0.5}]).find_address("12 Camden Road")


# Rule 5: too short to be an address -> not found, and OS is never asked
def test_too_short_is_not_sent_to_os():
    service = service_with([HOUSE])
    with pytest.raises(AddressNotFoundError):
        service.find_address("NW1")
    assert service.os_places_client.asked == []


# Rule 6: a street with no door number -> ask for the door number.
# The numbers in the postcode ("NW1 0JH") don't count as a door number.
@pytest.mark.parametrize("typed", ["Camden High Street", "Camden High Street NW1 0JH"])
def test_no_door_number_is_refused(typed):
    with pytest.raises(NoDoorNumberError):
        service_with([HOUSE]).find_address(typed)


# Rule 8: OS down -> fall back to the postcode typed at the end (less exact, still works)
def test_os_down_falls_back_to_postcode():
    address = service_with(broken=True).find_address("Flat 3, 18 Example Street, nw1 8ah")
    assert address.address_line == "Flat 3, 18 Example Street"
    assert address.postcode == "NW1 8AH"
    assert address.latitude == 51.5413
    assert address.exact is False


# Rule 8: OS down and no postcode typed -> we really can't help (router: 503)
def test_os_down_without_postcode():
    with pytest.raises(AddressSearchDownError):
        service_with(broken=True).find_address("12 Camden High Street")


# Rule 9: "Use my location" -> the nearest real address; nothing within 100 m -> not found
def test_my_location_becomes_an_address():
    assert service_with([HOUSE]).address_at(51.5367, -0.1406).address_line == "12 Camden High Street"
    with pytest.raises(AddressNotFoundError):
        service_with([]).address_at(51.5367, -0.1406)


# Rule 10: every address on the postcode, in normal case, each with its own map point
def test_postcode_lists_every_address():
    addresses = service_with([HOUSE, FLAT]).addresses_on_postcode("nw1 0jh")
    assert [a.address_line for a in addresses] == [
        "12 Camden High Street", "Flat 3, Albert House, 14 Camden High Street"]
    assert addresses[1].formatted_address == "Flat 3, Albert House, 14 Camden High Street, London, NW1 0JH"
    assert addresses[1].latitude == 51.5368


# Rule 10: a postcode with no addresses (or not a postcode at all) -> "Postcode not found"
def test_empty_or_bad_postcode_not_found():
    with pytest.raises(PostcodeNotFoundError):
        service_with([]).addresses_on_postcode("NW1 0JH")
    with pytest.raises(PostcodeNotFoundError):
        service_with([HOUSE]).addresses_on_postcode("hello!")


# OS down -> AddressSearchDownError (router: 503 "type your full address instead")
def test_postcode_list_when_os_down():
    with pytest.raises(AddressSearchDownError):
        service_with(broken=True).addresses_on_postcode("NW1 0JH")


# ---------- OsPlacesClient + its circuit breaker, with a fake requests.get ----------

class FakeResponse:
    def __init__(self, body, status_code=200):
        self.body, self.status_code = body, status_code

    def json(self):
        return self.body


# Each search goes to the right OS address, with the key and latitude/longitude asked for
def test_client_sends_key_and_right_searches():
    seen = []

    def fake_get(url, params, timeout):
        seen.append((url, params))
        return FakeResponse({"results": [{"DPA": HOUSE}]})

    client = OsPlacesClient(CircuitBreaker(), "test-key", http_get=fake_get)
    assert client.find("12 Camden High Street") == [HOUSE]
    client.nearest(51.5367, -0.1406)
    client.addresses_for_postcode("NW10JH")
    assert [url.rsplit("/", 1)[1] for url, _ in seen] == ["find", "nearest", "postcode"]
    assert all(p["key"] == "test-key" and p["output_srs"] == "EPSG:4326" for _, p in seen)
    assert seen[1][1]["point"] == "51.5367,-0.1406" and seen[1][1]["srs"] == "WGS84"


# 400 = OS works but that isn't a real postcode: "no addresses", not a failure for the breaker
def test_client_bad_postcode_is_not_a_failure():
    client = OsPlacesClient(CircuitBreaker(), "test-key",
                            http_get=lambda url, params, timeout: FakeResponse({}, 400))
    assert client.addresses_for_postcode("ZZ11ZZ") == []
    assert client.breaker.failure_count == 0


# OS not answering 3 times -> the breaker OPENS and the 4th call isn't even sent
def test_breaker_opens_when_os_is_down():
    calls = []

    def timing_out(url, params, timeout):
        calls.append(1)
        raise requests.Timeout("too slow")

    client = OsPlacesClient(CircuitBreaker(failure_threshold=3), "test-key", http_get=timing_out)
    for _ in range(4):
        with pytest.raises(AddressSearchDownError):
            client.find("12 Camden High Street")
    assert client.breaker.state == "OPEN"
    assert len(calls) == 3


# No key in .env -> treated as "down" straight away, OS is never called
def test_no_key_means_switched_off():
    client = OsPlacesClient(CircuitBreaker(), "", http_get=lambda *a, **k: 1 / 0)
    with pytest.raises(AddressSearchDownError):
        client.find("12 Camden High Street")
