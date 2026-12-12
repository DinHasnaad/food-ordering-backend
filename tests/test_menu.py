# test_menu.py
# Tests the RestaurantService.get_menu RULES using a FAKE repository.
# No PostgreSQL: restaurants and dishes are simple Python objects in lists.

from datetime import datetime
from types import SimpleNamespace      # makes a quick object, e.g. SimpleNamespace(name="x").name

import pytest

from app.opening_hours import UK
from app.services.restaurant_service import RestaurantNotFoundError, RestaurantService


# Helper: make a pretend menu_items row with sensible defaults
def make_dish(id, name, section, is_available=True):
    return SimpleNamespace(
        id=id, name=name, description=None, section=section, price=4.99,
        photo_url=None, diet_type="vegetarian", halal_status="not_applicable",
        prep_minutes=5, is_available=is_available, restaurant_id=1,
    )


# A fake repository with the two methods the service uses
class FakeRestaurantRepository:
    def __init__(self):
        # Crunch Corner (late night only) is listed FIRST on purpose
        self.restaurants = [
            SimpleNamespace(id=2, name="Crunch Corner", cuisine="Crisps", description=None, photo_url=None,
                            opening_hours={"mon": "17:00-02:00"}, delivery_fee=0.99),
            SimpleNamespace(id=1, name="Wrap Rapid", cuisine="Wraps", description=None, photo_url=None,
                            opening_hours={"mon": "11:00-23:00"}, delivery_fee=1.49),
        ]
        # Deliberately out of order: a Drink before a Main
        self.dishes = [
            make_dish(1, "Cola can", "Drinks"),
            make_dish(2, "Chicken wrap", "Mains"),
            make_dish(3, "Halloumi wrap", "Mains", is_available=False),
        ]

    def get_by_id(self, item_id):
        for restaurant in self.restaurants:
            if restaurant.id == item_id:
                return restaurant
        return None

    def list(self):
        return self.restaurants

    def get_menu_items(self, restaurant_id):
        return [d for d in self.dishes if d.restaurant_id == restaurant_id]


# Rule 2: sections come in the fixed order, and empty ones are skipped
def test_menu_sections_in_order_and_empty_skipped():
    service = RestaurantService(FakeRestaurantRepository())
    menu = service.get_menu(1)
    names = [section.section for section in menu.sections]
    assert names == ["Mains", "Drinks"]      # no Starters or Desserts, Mains before Drinks


# Rule 3: an unavailable dish is still sent, marked is_available=False
def test_unavailable_dish_is_kept():
    service = RestaurantService(FakeRestaurantRepository())
    mains = service.get_menu(1).sections[0].items
    halloumi = [dish for dish in mains if dish.name == "Halloumi wrap"][0]
    assert halloumi.is_available is False


# Rule 1: an unknown restaurant id raises RestaurantNotFoundError (router -> 404)
def test_unknown_restaurant_raises_error():
    service = RestaurantService(FakeRestaurantRepository())
    with pytest.raises(RestaurantNotFoundError):
        service.get_menu(999)


# Rule 5: the Home page list puts open restaurants first
def test_list_puts_open_restaurants_first():
    service = RestaurantService(FakeRestaurantRepository())
    monday_noon = datetime(2026, 12, 14, 12, 0, tzinfo=UK)   # Crunch Corner is closed at noon
    cards = service.list_restaurants(now=monday_noon)
    assert [card.name for card in cards] == ["Wrap Rapid", "Crunch Corner"]
    assert cards[1].is_open is False
