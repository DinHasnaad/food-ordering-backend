# test_ready_fast.py (#42)
# The "Ready fast near you" rules in restaurant_service.py (Rules 18-20),
# with a fake repository (no database).

from types import SimpleNamespace

from app.services.restaurant_service import RestaurantService
from tests.test_location import CUSTOMER, MONDAY_NOON, FakeRestaurantRepository


def dish(id, restaurant_id, name, prep, price):
    return SimpleNamespace(id=id, restaurant_id=restaurant_id, name=name, section="Drinks",
                           prep_minutes=prep,
                           price=price, diet_type="vegetarian", halal_status="not_applicable")


# The 3 restaurants from test_location ("Far Away" 1, "Next Door" 2, "Too Far" 3)
# + their available dishes, already sorted quickest first then cheapest (like the real query)
class FakeReadyFastRepository(FakeRestaurantRepository):
    def __init__(self):
        self.asked_for = None

    def quickest_dishes(self, restaurant_ids):
        self.asked_for = sorted(restaurant_ids)
        everything = [
            dish(10, 2, "Crisps", 0, 1.20),
            dish(11, 2, "Can of cola", 0, 1.50),      # same restaurant as Crisps
            dish(12, 3, "Too far toastie", 1, 3.00),
            dish(13, 1, "Wrap", 7, 5.49),
        ]
        return [d for d in everything if d.restaurant_id in restaurant_ids]


# Rule 18: "Too Far" doesn't deliver to me, so its dish is never asked for
# Rule 19: quickest first
# Rule 20: one dish per restaurant (Can of cola is skipped: Next Door already has Crisps)
def test_quickest_dish_per_restaurant_that_delivers():
    repo = FakeReadyFastRepository()
    dishes = RestaurantService(repo).ready_fast(now=MONDAY_NOON,
                                                latitude=CUSTOMER[0], longitude=CUSTOMER[1])
    assert repo.asked_for == [1, 2]
    assert [(d.name, d.restaurant_name) for d in dishes] == [("Crisps", "Next Door"),
                                                             ("Wrap", "Far Away")]
    assert dishes[0].prep_minutes == 0 and dishes[0].price == 1.20


# The row is cut at "count" dishes
def test_count_limits_the_row():
    dishes = RestaurantService(FakeReadyFastRepository()).ready_fast(now=MONDAY_NOON, count=1)
    assert [d.name for d in dishes] == ["Crisps"]


# Rule 18: a CLOSED restaurant's dishes are left out
def test_closed_restaurants_left_out():
    repo = FakeReadyFastRepository()
    closed = repo.list()
    closed[1].opening_hours = {}            # Next Door: no opening hours = closed today
    repo.list = lambda: closed
    dishes = RestaurantService(repo).ready_fast(now=MONDAY_NOON,
                                                latitude=CUSTOMER[0], longitude=CUSTOMER[1])
    assert [d.name for d in dishes] == ["Wrap"]
