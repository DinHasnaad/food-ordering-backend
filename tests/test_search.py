# test_search.py (#36)
# Part 1: the search RULES in restaurant_service.py, with a fake repository (no database).
# Part 2: the REAL PostgreSQL full-text search ("pizzas" finds "Pizza"), which only the
#         database can do. Part 2 is skipped when PostgreSQL isn't running, so the
#         other tests still pass anywhere.

from types import SimpleNamespace

import pytest

from app.services.restaurant_service import RestaurantService
from tests.test_cart import MONDAY_NOON
from tests.test_menu import FakeRestaurantRepository


# The fake from test_menu (Crunch Corner id 2, Wrap Rapid id 1) + a pretend search:
# "wrap" matches Wrap Rapid's name AND two of its dishes; "crisps" matches Crunch Corner
class FakeSearchRepository(FakeRestaurantRepository):
    def __init__(self):
        super().__init__()
        self.searched = []

    def search(self, words):
        self.searched.append(words)
        return {"wrap": {1: ["Bacon wrap", "Chicken wrap"]},
                "crisps": {2: []}}.get(words.lower(), {})


# ---------- Part 1: the rules ----------

# Rules 15 + 17: a dish match brings its restaurant, with the matching dish names
def test_dish_match_returns_restaurant_with_dishes():
    results = RestaurantService(FakeSearchRepository()).search("wrap", now=MONDAY_NOON)
    assert [r.name for r in results] == ["Wrap Rapid"]
    assert results[0].matching_dishes == ["Bacon wrap", "Chicken wrap"]


# Rule 15: a restaurant match (its cuisine) with no dish match -> empty dish list
def test_restaurant_match_without_dishes():
    results = RestaurantService(FakeSearchRepository()).search("crisps", now=MONDAY_NOON)
    assert [r.name for r in results] == ["Crunch Corner"]
    assert results[0].matching_dishes == []


# Nothing matches -> empty list (the page shows "Nothing found for ...")
def test_no_results():
    assert RestaurantService(FakeSearchRepository()).search("sushi", now=MONDAY_NOON) == []


# Rule 14: one letter (or spaces) -> no results, and the database is never asked
def test_too_short_is_not_searched():
    repo = FakeSearchRepository()
    assert RestaurantService(repo).search(" w ", now=MONDAY_NOON) == []
    assert repo.searched == []


# ---------- Part 2: real PostgreSQL ----------

def real_repository():
    # Connect to the real database from .env; skip these tests if it isn't running
    try:
        from sqlalchemy import text

        from app.database import SessionLocal
        from app.repositories.restaurant_repository import RestaurantRepository
        import app.models  # noqa: F401  (so SQLAlchemy knows every table)
        db = SessionLocal()
        db.execute(text("SELECT 1"))
    except Exception:
        pytest.skip("PostgreSQL is not running")
    return db, RestaurantRepository(db)


# Rule 15: a PLURAL word finds the singular, because both become the stem 'pizza'
def test_real_plural_finds_singular():
    db, repo = real_repository()
    with db:
        assert repo.search("pizzas") == repo.search("pizza")
        assert repo.search("pizza") != {}       # Safa Pizza Slice (sample data)


# Rule 15: a word that is in no restaurant or dish -> nothing
def test_real_no_match():
    db, repo = real_repository()
    with db:
        assert repo.search("zzqx") == {}
