# test_menu.py
# Tests the RestaurantService.get_menu RULES using a FAKE repository.
# No PostgreSQL: restaurants and dishes are simple Python objects in lists.

from datetime import datetime
from types import SimpleNamespace      # makes a quick object, e.g. SimpleNamespace(name="x").name

import pytest

from app.opening_hours import UK
from app.services.restaurant_service import RestaurantNotFoundError, RestaurantService, UnknownAllergenError
from app.services.restaurant_service import UnknownFilterError   # NEW (#37)


# Helper: make a pretend menu_items row with sensible defaults
# NEW (#53, #55): sizes and allergens can be given too (default: none).
# allergens are given as names and turned into pretend Allergen rows (objects with .name)
# NEW (#37): diet and halal can be given too (default: vegetarian, meat-free)
def make_dish(id, name, section, is_available=True, sizes=None, allergens=None,
              diet="vegetarian", halal="not_applicable"):
    return SimpleNamespace(
        id=id, name=name, description=None, section=section, price=4.99,
        photo_url=None, diet_type=diet, halal_status=halal,
        prep_minutes=5, is_available=is_available, restaurant_id=1,
        sizes=sizes or [],
        allergens=[SimpleNamespace(name=a) for a in (allergens or [])],
    )


# A fake repository with the two methods the service uses
class FakeRestaurantRepository:
    def __init__(self):
        # Crunch Corner (late night only) is listed FIRST on purpose
        self.restaurants = [
            SimpleNamespace(id=2, name="Crunch Corner", cuisine="Crisps", description=None, photo_url=None,
                            opening_hours={"mon": "17:00-02:00"}, delivery_fee=0.99,
                            address_line="48 Chalk Farm Road", postcode="NW1 8AJ"),
            SimpleNamespace(id=1, name="Wrap Rapid", cuisine="Wraps", description=None, photo_url=None,
                            opening_hours={"mon": "11:00-23:00"}, delivery_fee=1.49,
                            address_line="12 Camden High Street", postcode="NW1 0JH"),
        ]
        # Deliberately out of order: a Drink before a Main
        self.dishes = [
            make_dish(1, "Cola can", "Drinks",
                      sizes=[SimpleNamespace(id=1, name="Small", price=4.99),
                             SimpleNamespace(id=2, name="Large", price=5.99)]),
            make_dish(2, "Chicken wrap", "Mains", allergens=["cereals containing gluten", "eggs"],
                      diet="non_veg", halal="halal"),
            make_dish(4, "Bacon wrap", "Mains", diet="non_veg", halal="non_halal"),   # NEW (#37)
            make_dish(5, "Vegan smoothie", "Drinks", diet="vegan"),                   # NEW (#37)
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

    # NEW (tile labels): no label rows here, so every tile has no icons (the label
    # rules have their own tests in test_tile_labels.py)
    def dish_label_rows(self, seafood_allergens):
        return []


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


# NEW (#53, #55): the menu sends each dish's sizes and allergens, and the restaurant's address
def test_menu_has_sizes_allergens_and_address():
    service = RestaurantService(FakeRestaurantRepository())
    menu = service.get_menu(1)
    assert menu.address_line == "12 Camden High Street"
    mains, drinks = menu.sections
    chicken = mains.items[0]
    assert [a.name for a in chicken.allergens] == ["cereals containing gluten", "eggs"]
    assert chicken.sizes == []                       # one size only
    cola = drinks.items[0]
    assert [size.name for size in cola.sizes] == ["Small", "Large"]
    assert cola.sizes[1].price == 5.99


# NEW Rule 7 (#55): free_from hides every dish that contains one of those allergens
def test_free_from_hides_dishes_with_that_allergen():
    service = RestaurantService(FakeRestaurantRepository())
    menu = service.get_menu(1, free_from=["eggs"])
    names = [dish.name for section in menu.sections for dish in section.items]
    assert "Chicken wrap" not in names               # it contains eggs
    assert "Cola can" in names                       # no allergens, still shown


# NEW Rule 6 (#55): a name that isn't one of the 14 UK allergens -> error (router -> 400)
def test_unknown_allergen_raises_error():
    service = RestaurantService(FakeRestaurantRepository())
    with pytest.raises(UnknownAllergenError):
        service.get_menu(1, free_from=["chocolate"])


# Helper (#37): the names of every dish left on a menu
def dish_names(menu):
    return [dish.name for section in menu.sections for dish in section.items]


# NEW Rule 9 (#37): each diet filter keeps only that diet type
def test_diet_filter():
    service = RestaurantService(FakeRestaurantRepository())
    assert dish_names(service.get_menu(1, diet="non_veg")) == ["Chicken wrap", "Bacon wrap"]
    assert dish_names(service.get_menu(1, diet="vegan")) == ["Vegan smoothie"]
    assert "Halloumi wrap" in dish_names(service.get_menu(1, diet="vegetarian"))


# NEW Rule 10 (#37): "halal" keeps halal AND meat-free dishes; "non_halal" only non-halal ones
def test_halal_filter():
    service = RestaurantService(FakeRestaurantRepository())
    halal_names = dish_names(service.get_menu(1, halal="halal"))
    assert "Chicken wrap" in halal_names and "Cola can" in halal_names
    assert "Bacon wrap" not in halal_names
    assert dish_names(service.get_menu(1, halal="non_halal")) == ["Bacon wrap"]


# NEW Rules 9 + 10 (#37): both filters together, e.g. halal meat only
def test_diet_and_halal_together():
    service = RestaurantService(FakeRestaurantRepository())
    assert dish_names(service.get_menu(1, diet="non_veg", halal="halal")) == ["Chicken wrap"]


# NEW (#37): no matching dishes -> no sections at all (the page shows "No dishes match this filter")
def test_filter_with_no_matches():
    service = RestaurantService(FakeRestaurantRepository())
    assert service.get_menu(1, diet="vegan", halal="non_halal").sections == []


# NEW Rule 8 (#37): an unknown diet or halal value -> error (router -> 400)
def test_unknown_filter_raises_error():
    service = RestaurantService(FakeRestaurantRepository())
    with pytest.raises(UnknownFilterError):
        service.get_menu(1, diet="pescatarian")
    with pytest.raises(UnknownFilterError):
        service.get_menu(1, halal="kosher")
