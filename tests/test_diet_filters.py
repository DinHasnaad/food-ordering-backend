# test_diet_filters.py (home diet filters)
# The Home page Veg / Non-veg buttons (Rule 22), Halal / Non-halal buttons (Rules 25-26) and searches for a dish LABEL such as
# "Non-Halal" or "vegan" (Rules 23-24), with a fake repository (no database).
# Part 2 checks the REAL SQL of dishes_with_labels; it is skipped when PostgreSQL isn't running.

import pytest

from app.services.restaurant_service import RestaurantService, UnknownFilterError
from tests.test_cart import MONDAY_NOON
from tests.test_menu import FakeRestaurantRepository
from tests.test_search import FakeSearchRepository, real_repository


# The fake from test_menu (Wrap Rapid id 1, Crunch Corner id 2) + a pretend
# dishes_with_labels that works like the real one:
#   Wrap Rapid: Chicken wrap (non_veg, halal), Bacon wrap (non_veg, non_halal),
#               4 veggie starters (vegetarian, not_applicable)
#   Crunch Corner: only a vegan DRINK, which never counts
class FakeLabelRepository(FakeSearchRepository):
    DISHES = [
        (1, "Chicken wrap", "Mains", "non_veg", "halal"),
        (1, "Bacon wrap", "Mains", "non_veg", "non_halal"),
        (1, "Cheese bites", "Starters", "vegetarian", "not_applicable"),
        (1, "Chips", "Starters", "vegan", "not_applicable"),
        (1, "Onion rings", "Starters", "vegetarian", "not_applicable"),
        (1, "Veggie samosa", "Starters", "vegetarian", "not_applicable"),
        (2, "Vegan smoothie", "Drinks", "vegan", "not_applicable"),
    ]

    def __init__(self):
        super().__init__()
        self.label_calls = []

    def dishes_with_labels(self, diet_types=None, halal_statuses=None):
        self.label_calls.append((diet_types, halal_statuses))
        matches = {}
        for restaurant_id, name, section, diet, halal in sorted(self.DISHES, key=lambda d: d[1]):
            if section == "Drinks":
                continue
            if diet_types and diet not in diet_types:
                continue
            if halal_statuses and halal not in halal_statuses:
                continue
            matches.setdefault(restaurant_id, []).append(name)
        return matches


# ---------- Part 1: the rules ----------

# Rule 22: "Veg" keeps restaurants with a vegetarian or vegan dish (drinks don't count)
def test_veg_button_keeps_only_restaurants_with_veg_food():
    cards = RestaurantService(FakeLabelRepository()).list_restaurants(now=MONDAY_NOON, diet="veg")
    assert [card.name for card in cards] == ["Wrap Rapid"]


# Rule 22: "Non-veg" keeps restaurants with a non-veg dish
def test_non_veg_button():
    cards = RestaurantService(FakeLabelRepository()).list_restaurants(now=MONDAY_NOON, diet="non_veg")
    assert [card.name for card in cards] == ["Wrap Rapid"]


# Rule 22: no button pressed -> every restaurant, and the labels are never asked for
def test_no_button_lists_everything():
    repo = FakeLabelRepository()
    cards = RestaurantService(repo).list_restaurants(now=MONDAY_NOON)
    assert len(cards) == 2
    assert repo.label_calls == []


# Rule 22: an unknown button value -> UnknownFilterError (the router turns it into a 400)
def test_unknown_diet_button():
    with pytest.raises(UnknownFilterError):
        RestaurantService(FakeLabelRepository()).list_restaurants(now=MONDAY_NOON, diet="fish")


# Rule 25: "Halal" keeps restaurants with a halal dish
def test_halal_button():
    cards = RestaurantService(FakeLabelRepository()).list_restaurants(now=MONDAY_NOON, halal="halal")
    assert [card.name for card in cards] == ["Wrap Rapid"]


# Rule 25: "Non-halal" asks only for non_halal dishes
def test_non_halal_button():
    repo = FakeLabelRepository()
    cards = RestaurantService(repo).list_restaurants(now=MONDAY_NOON, halal="non_halal")
    assert [card.name for card in cards] == ["Wrap Rapid"]
    assert repo.label_calls == [(None, ["non_halal"])]


# Rule 25: an unknown halal value -> UnknownFilterError (the router turns it into a 400)
def test_unknown_halal_button():
    with pytest.raises(UnknownFilterError):
        RestaurantService(FakeLabelRepository()).list_restaurants(now=MONDAY_NOON, halal="kosher")


# Rule 26: Veg + Halal together -> checked one by one, so Wrap Rapid (veggie starters
# AND a halal wrap) stays, even though no single dish is both
def test_veg_and_halal_together():
    repo = FakeLabelRepository()
    cards = RestaurantService(repo).list_restaurants(now=MONDAY_NOON, diet="veg", halal="halal")
    assert [card.name for card in cards] == ["Wrap Rapid"]
    assert len(repo.label_calls) == 2


# Rule 26: a restaurant must pass BOTH buttons. Crunch Corner gets a halal dish here but
# has no veggie food (its only veg item is a drink), so Veg + Halal drops it.
def test_both_buttons_must_match():
    repo = FakeLabelRepository()
    repo.DISHES = FakeLabelRepository.DISHES + [(2, "Halal nuggets", "Mains", "non_veg", "halal")]
    halal_only = RestaurantService(repo).list_restaurants(now=MONDAY_NOON, halal="halal")
    both = RestaurantService(repo).list_restaurants(now=MONDAY_NOON, diet="veg", halal="halal")
    assert len(halal_only) == 2
    assert [card.name for card in both] == ["Wrap Rapid"]


# Rule 23: every way of typing non-halal finds the non-halal dish
@pytest.mark.parametrize("typed", ["non halal", "Non-Halal", "Non-halal", "non_halal", "  NON   HALAL "])
def test_non_halal_search_any_spelling(typed):
    results = RestaurantService(FakeLabelRepository()).search(typed, now=MONDAY_NOON)
    assert [r.name for r in results] == ["Wrap Rapid"]
    assert results[0].matching_dishes == ["Bacon wrap"]


# Rule 23: "halal" on its own finds the halal dish only (not the non-halal one)
def test_halal_search():
    results = RestaurantService(FakeLabelRepository()).search("Halal", now=MONDAY_NOON)
    assert results[0].matching_dishes == ["Chicken wrap"]


# Rule 24: more than 3 matching dishes -> the first 3 (A to Z) + "+N more"
def test_label_search_shortens_long_lists():
    results = RestaurantService(FakeLabelRepository()).search("veg", now=MONDAY_NOON)
    assert results[0].matching_dishes == ["Cheese bites", "Chips", "Onion rings", "+1 more"]


# Rule 23: normal words still use the full-text search, not the labels
def test_normal_words_still_use_full_text_search():
    repo = FakeLabelRepository()
    results = RestaurantService(repo).search("wrap", now=MONDAY_NOON)
    assert results[0].matching_dishes == ["Bacon wrap", "Chicken wrap"]
    assert repo.label_calls == []


# ---------- Part 2: real PostgreSQL ----------

# The real SQL: non-halal dishes are all non_halal, and drinks are never included
def test_real_dishes_with_labels():
    db, repo = real_repository()
    with db:
        from sqlalchemy import select
        from app.models.menu_item import MenuItem
        matches = repo.dishes_with_labels(halal_statuses=["non_halal"])
        for names in matches.values():
            for name in names:
                dish = db.scalars(select(MenuItem).where(MenuItem.name == name)).first()
                assert dish.halal_status == "non_halal"
                assert dish.section != "Drinks"
