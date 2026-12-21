# test_assistant_tools.py (RAG step R1)
# Tests the RULES in app/assistant/tools.py with FAKE repositories (no database, no AI).
# Restaurants and dishes come from the test_menu fake: Wrap Rapid (id 1, open Monday noon)
# with Chicken wrap (gluten, eggs, halal), Bacon wrap (non-halal), Vegan smoothie, Cola can,
# Halloumi wrap (SOLD OUT); Crunch Corner (id 2) is closed at Monday noon.

from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

from app.assistant.tools import AssistantTools, to_uk_allergens
from app.services.restaurant_service import RestaurantService, UnknownAllergenError
from tests.test_cart import MONDAY_NOON
from tests.test_menu import FakeRestaurantRepository


def make_tools(checkout_service=None):
    return AssistantTools(RestaurantService(FakeRestaurantRepository()), checkout_service)


def dish_names(dishes):
    return sorted(d["dish"] for d in dishes)


# Rule 1: everyday words become UK allergen names; "nuts" means BOTH kinds of nut
def test_everyday_allergen_words():
    assert to_uk_allergens(["Nuts", "dairy"]) == ["peanuts", "tree nuts", "milk"]
    assert to_uk_allergens(["gluten", "eggs"]) == ["cereals containing gluten", "eggs"]


# Rule 1: an unknown allergen is refused, never silently ignored
def test_unknown_allergen_is_refused():
    with pytest.raises(UnknownAllergenError):
        to_uk_allergens(["chocolate"])


# Rules 2 + 3: only OPEN restaurants (Crunch Corner is closed) and no sold-out dishes
def test_find_dishes_open_and_available_only():
    dishes = make_tools().find_dishes(now=MONDAY_NOON)
    assert dish_names(dishes) == ["Bacon wrap", "Chicken wrap", "Cola can", "Vegan smoothie"]
    assert all(d["restaurant"] == "Wrap Rapid" for d in dishes)


# Rule 3: free from gluten hides the Chicken wrap (same filter as the menu page)
def test_find_dishes_free_from():
    dishes = make_tools().find_dishes(free_from=["gluten"], now=MONDAY_NOON)
    assert "Chicken wrap" not in dish_names(dishes)
    assert "Bacon wrap" in dish_names(dishes)


# Rule 3: the halal filter keeps halal AND meat-free dishes, not the Bacon wrap
def test_find_dishes_halal():
    dishes = make_tools().find_dishes(halal="halal", now=MONDAY_NOON)
    assert "Bacon wrap" not in dish_names(dishes)
    assert "Chicken wrap" in dish_names(dishes)


# Rule 4: "wraps" (plural) finds the wraps; the cuisine counts too
def test_find_dishes_words():
    assert dish_names(make_tools().find_dishes(words="wraps", now=MONDAY_NOON)) == \
        ["Bacon wrap", "Chicken wrap", "Cola can", "Vegan smoothie"]   # cuisine "Wraps" matches all
    assert dish_names(make_tools().find_dishes(words="smoothie", now=MONDAY_NOON)) == ["Vegan smoothie"]


# Rule 5: exact facts by name; a dish with no allergens says so in words
def test_dish_facts():
    facts = make_tools().dish_facts("chicken wrap")
    assert facts[0]["allergens"] == ["cereals containing gluten", "eggs"]
    assert facts[0]["halal"] == "halal"
    assert make_tools().dish_facts("vegan smoothie")[0]["allergens"] == "no listed allergens"


# A fake checkout_service with ONE order for customer 7 (and none for anyone else)
NOW = datetime(2026, 12, 21, 12, 0, tzinfo=timezone.utc)


class FakeCheckoutService:
    def __init__(self):
        self.order = SimpleNamespace(
            id=5, order_number="ST-10005", restaurant_name="Wrap Rapid", status="preparing",
            payment_status="succeeded", promised_at=NOW + timedelta(minutes=12, seconds=10),
            can_cancel=False, items=[SimpleNamespace(quantity=2, name="Chicken wrap")])

    def list_orders(self, user_id):
        return [self.order] if user_id == 7 else []

    def get_order(self, user_id, order_id):
        return self.order


# Rule 6: my newest order, with minutes left rounded UP (12 min 10 s -> 13)
def test_my_order():
    order = make_tools(FakeCheckoutService()).my_order(7, now=NOW)
    assert order["order_number"] == "ST-10005"
    assert order["status"] == "preparing"
    assert order["minutes_left"] == 13
    assert order["items"] == ["2 x Chicken wrap"]


# Rule 6: not logged in, someone else, or a wrong order number -> nothing
def test_my_order_only_mine():
    tools = make_tools(FakeCheckoutService())
    assert tools.my_order(None) is None
    assert tools.my_order(8) is None
    assert tools.my_order(7, order_number="ST-99999") is None
    assert tools.my_order(7, order_number="st-10005", now=NOW)["status"] == "preparing"
