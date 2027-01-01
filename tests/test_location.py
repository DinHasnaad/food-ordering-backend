# test_location.py
# Tests the #17 location RULES with FAKES: no internet, no PostgreSQL.
# - LocationService with a fake postcodes.io client
# - PostcodeClient + CircuitBreaker with a fake http_get
# - RestaurantService.list_restaurants with a customer location

from datetime import datetime
from types import SimpleNamespace

import pytest
import requests

from app.circuit_breaker import CircuitBreaker
from app.opening_hours import UK
from app.postcode_client import PostcodeClient, PostcodeNotFoundError, PostcodeServiceDownError
from app.services.location_service import LocationService
from app.services.restaurant_service import RestaurantService

# ---------- LocationService (postcode -> location) ----------

# A fake postcodes.io client that only knows one postcode
class FakePostcodeClient:
    def lookup(self, postcode):
        if postcode == "NW18AH":
            return 51.5413, -0.1466, "NW1 8AH"
        raise PostcodeNotFoundError("Postcode not found")

    def autocomplete(self, partial):
        return ["NW1 8AA", "NW1 8AB"]


# Rules 1 and 3: a good postcode in lower case with spaces is cleaned and found
def test_good_postcode_gives_location():
    service = LocationService(FakePostcodeClient())
    location = service.find_postcode(" nw1 8ah ")
    assert location.postcode == "NW1 8AH"
    assert location.latitude == 51.5413


# Rule 3: a postcode postcodes.io doesn't know -> "Postcode not found"
def test_bad_postcode_not_found():
    service = LocationService(FakePostcodeClient())
    with pytest.raises(PostcodeNotFoundError):
        service.find_postcode("ZZ99 9ZZ")


# Rule 2: something that can't be a postcode is refused without asking postcodes.io
def test_nonsense_postcode_not_found():
    service = LocationService(FakePostcodeClient())
    with pytest.raises(PostcodeNotFoundError):
        service.find_postcode("hello!")


# Rule 4: fewer than 3 characters -> no suggestions
def test_suggestions_need_3_characters():
    service = LocationService(FakePostcodeClient())
    assert service.suggest_postcodes("NW") == []
    assert service.suggest_postcodes("NW1 8") == ["NW1 8AA", "NW1 8AB"]


# ---------- PostcodeClient + circuit breaker ----------

# A fake http_get that always fails like a dead server, and counts its calls
class DeadServer:
    def __init__(self):
        self.calls = 0

    def __call__(self, url, params=None, timeout=None):   # __call__ lets us use the object like a function
        self.calls = self.calls + 1
        raise requests.ConnectionError("no connection")


# After 3 failures the breaker OPENs, and the 4th call is blocked WITHOUT calling postcodes.io
def test_breaker_opens_after_3_failures():
    dead = DeadServer()
    client = PostcodeClient(CircuitBreaker(failure_threshold=3, recovery_timeout=30), http_get=dead)
    for _ in range(3):
        with pytest.raises(PostcodeServiceDownError):
            client.lookup("NW18AH")
    with pytest.raises(PostcodeServiceDownError):
        client.lookup("NW18AH")
    assert dead.calls == 3              # the 4th call never reached the server
    assert client.breaker.state == "OPEN"


# A 404 from postcodes.io means "unknown postcode", NOT "service down": breaker stays CLOSED
def test_404_is_not_a_failure():
    fake_404 = lambda url, params=None, timeout=None: SimpleNamespace(status_code=404)
    client = PostcodeClient(CircuitBreaker(), http_get=fake_404)
    with pytest.raises(PostcodeNotFoundError):
        client.lookup("ZZ999ZZ")
    assert client.breaker.state == "CLOSED"


# ---------- RestaurantService: delivers to me, nearest first ----------

ALWAYS_OPEN = {day: "00:00-23:59" for day in ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]}


def make_restaurant(id, name, latitude, longitude, radius):
    return SimpleNamespace(id=id, name=name, cuisine="Wraps", description=None, photo_url=None,
                           opening_hours=ALWAYS_OPEN, delivery_fee=1.49,
                           latitude=latitude, longitude=longitude, delivery_radius_miles=radius)


class FakeRestaurantRepository:
    # NEW (#72): longest dish prep per restaurant id (every fake restaurant: 7 minutes)
    def longest_prep_by_restaurant(self):
        return {1: 7, 2: 7, 3: 7}

    # NEW (tile labels): no label rows, so no icons (tested in test_tile_labels.py)
    def dish_label_rows(self, seafood_allergens):
        return []

    def list(self):
        return [
            make_restaurant(1, "Far Away", 51.5600, -0.1400, 3),     # about 1.3 miles north
            make_restaurant(2, "Next Door", 51.5415, -0.1460, 3),    # a few metres away
            make_restaurant(3, "Too Far", 51.5000, -0.1200, 2),      # about 3 miles, radius only 2
        ]


CUSTOMER = (51.5413, -0.1466)          # NW1 8AH
MONDAY_NOON = datetime(2026, 12, 14, 12, 0, tzinfo=UK)


# Rules 6 and 7: only restaurants that deliver to me, nearest first, with miles
def test_nearest_first_and_outside_radius_hidden():
    service = RestaurantService(FakeRestaurantRepository())
    cards = service.list_restaurants(now=MONDAY_NOON, latitude=CUSTOMER[0], longitude=CUSTOMER[1])
    assert [card.name for card in cards] == ["Next Door", "Far Away"]   # "Too Far" is hidden
    assert cards[0].distance_miles == 0.0
    assert cards[1].distance_miles == 1.3


# No location given -> every restaurant, no distance (the old behaviour still works)
def test_no_location_shows_all_without_distance():
    service = RestaurantService(FakeRestaurantRepository())
    cards = service.list_restaurants(now=MONDAY_NOON)
    assert len(cards) == 3
    assert cards[0].distance_miles is None



# ---------- #72: quick restaurants (20 min or less) first, slower ones after ----------

class FakeQuickSlowRepository:
    def longest_prep_by_restaurant(self):
        return {1: 7, 2: 12, 3: 7}

    # NEW (tile labels): no label rows, so no icons
    def dish_label_rows(self, seafood_allergens):
        return []

    def list(self):
        return [
            # 0.0 miles, prep 12 -> 12 + 5 + 5 = 22 min: SLOW even though it's nearest
            make_restaurant(2, "Slow Pizza", 51.5415, -0.1460, 3),
            # ~1.3 miles, prep 7 -> 7 + 5 + 5 = 17 min: QUICK
            make_restaurant(1, "Quick Wraps", 51.5600, -0.1400, 3),
            # ~3 miles but radius 2 -> not shown at all
            make_restaurant(3, "Too Far", 51.5000, -0.1200, 2),
        ]


# Rules 11 and 12: quick first (even if further away), then slow with its minutes; outside radius hidden
def test_quick_restaurants_first_then_slower_ones():
    service = RestaurantService(FakeQuickSlowRepository())
    cards = service.list_restaurants(now=MONDAY_NOON, latitude=CUSTOMER[0], longitude=CUSTOMER[1])
    assert [card.name for card in cards] == ["Quick Wraps", "Slow Pizza"]
    assert cards[0].estimated_minutes == 17 and cards[0].is_quick is True
    assert cards[1].estimated_minutes == 22 and cards[1].is_quick is False
