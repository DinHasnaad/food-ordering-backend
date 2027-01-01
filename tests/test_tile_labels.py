# test_tile_labels.py (tile labels)
# The label icons on each Home page tile (Rules 27-28), with a fake repository (no database).
# Part 2 checks the REAL SQL of dish_label_rows; it is skipped when PostgreSQL isn't running.

from app.services.restaurant_service import SEAFOOD_ALLERGENS, RestaurantService
from tests.test_cart import MONDAY_NOON
from tests.test_menu import FakeRestaurantRepository
from tests.test_search import real_repository


# The fake from test_menu (Crunch Corner id 2, Wrap Rapid id 1) + pretend label rows,
# shaped like the real ones: (restaurant id, diet_type, halal_status, has_seafood)
class FakeTileLabelRepository(FakeRestaurantRepository):
    def __init__(self, rows):
        super().__init__()
        self.rows = rows
        self.asked_for = None

    def dish_label_rows(self, seafood_allergens):
        self.asked_for = seafood_allergens
        return self.rows


def labels_of(rows):
    cards = RestaurantService(FakeTileLabelRepository(rows)).list_restaurants(now=MONDAY_NOON)
    return {card.name: card.labels for card in cards}


# Rule 27: each label comes from the restaurant's own dishes
def test_labels_come_from_the_dishes():
    labels = labels_of([
        (1, "non_veg", "halal", False),
        (1, "vegetarian", "not_applicable", False),
        (2, "vegan", "not_applicable", False),
    ])
    assert labels == {"Wrap Rapid": ["halal", "veg"], "Crunch Corner": ["vegan"]}


# Rule 27: "not_applicable" gives no halal icon, and a restaurant with no food rows has no icons
def test_not_applicable_and_no_food_give_no_icons():
    labels = labels_of([(1, "vegetarian", "not_applicable", False)])
    assert labels == {"Wrap Rapid": ["veg"], "Crunch Corner": []}


# Rule 27: a dish with a seafood allergen gives "fish"; the service asks for the 3 seafood allergens
def test_seafood_gives_fish():
    repo = FakeTileLabelRepository([(1, "non_veg", "non_halal", True)])
    cards = RestaurantService(repo).list_restaurants(now=MONDAY_NOON)
    wrap_rapid = next(card for card in cards if card.name == "Wrap Rapid")
    assert wrap_rapid.labels == ["non_halal", "fish"]
    assert repo.asked_for == ["fish", "crustaceans", "molluscs"]


# Rule 28: always the same order (halal, non_halal, veg, vegan, fish), whatever order the rows come in
def test_labels_always_in_the_same_order():
    labels = labels_of([
        (1, "vegan", "not_applicable", False),
        (1, "non_veg", "non_halal", True),
        (1, "vegetarian", "not_applicable", False),
        (1, "non_veg", "halal", False),
    ])
    assert labels["Wrap Rapid"] == ["halal", "non_halal", "veg", "vegan", "fish"]


# Rules 27-28: search results are built from the same cards, so they carry the labels too
def test_search_results_have_labels():
    repo = FakeTileLabelRepository([(1, "non_veg", "halal", False)])
    repo.search = lambda words: {1: ["Chicken wrap"]}   # pretend "wrap" matched Wrap Rapid
    service = RestaurantService(repo)
    results = service.search("wrap", now=MONDAY_NOON)
    assert results[0].labels == ["halal"]


# ---------- Part 2: real PostgreSQL ----------

# The real SQL: every row is a known diet/halal value, and no drink is counted
def test_real_dish_label_rows():
    db, repo = real_repository()
    with db:
        rows = repo.dish_label_rows(SEAFOOD_ALLERGENS)
        assert rows, "the sample data has dishes"
        for restaurant_id, diet, halal, has_seafood in rows:
            assert diet in ("vegetarian", "vegan", "non_veg")
            assert halal in ("halal", "non_halal", "not_applicable")
            assert has_seafood in (True, False)
