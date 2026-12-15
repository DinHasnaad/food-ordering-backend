# test_cart.py
# Tests the CartService RULES (#15, #53) using FAKE repositories.
# No PostgreSQL: dishes, sizes and cart lines are simple Python objects in lists.

from datetime import datetime
from types import SimpleNamespace

import pytest

from app.opening_hours import UK
from app.schemas.cart import CartAdd
from app.services.cart_service import (CannotAddError, CartNotFoundError, CartService,
                                       OtherRestaurantError)

# A Monday at 12:00 UK time: Wrap Rapid is open, Crunch Corner (17:00-02:00) is closed
MONDAY_NOON = datetime(2026, 12, 14, 12, 0, tzinfo=UK)

# Pretend sizes for the smoothie (id 10 = Small, id 11 = Large)
SMALL = SimpleNamespace(id=10, name="Small", price=3.99)
LARGE = SimpleNamespace(id=11, name="Large", price=5.49)


# Fake restaurant repository: only the 2 methods the cart service uses
class FakeRestaurantRepository:
    def __init__(self):
        self.restaurants = {
            1: SimpleNamespace(id=1, name="Wrap Rapid", opening_hours={"mon": "11:00-23:00"}),
            2: SimpleNamespace(id=2, name="Smoothie Spot", opening_hours={"mon": "08:00-20:00"}),
            3: SimpleNamespace(id=3, name="Crunch Corner", opening_hours={"mon": "17:00-02:00"}),
        }
        self.dishes = {
            1: SimpleNamespace(id=1, name="Chicken wrap", price=5.49, restaurant_id=1,
                               photo_url=None, is_available=True, sizes=[]),
            2: SimpleNamespace(id=2, name="Halloumi wrap", price=5.99, restaurant_id=1,
                               photo_url=None, is_available=False, sizes=[]),
            3: SimpleNamespace(id=3, name="Berry smoothie", price=3.99, restaurant_id=2,
                               photo_url=None, is_available=True, sizes=[SMALL, LARGE]),
            4: SimpleNamespace(id=4, name="Nachos", price=3.49, restaurant_id=3,
                               photo_url=None, is_available=True, sizes=[]),
        }

    def get_by_id(self, item_id):
        return self.restaurants.get(item_id)     # .get gives None if the key isn't there

    def get_menu_item(self, menu_item_id):
        return self.dishes.get(menu_item_id)


# Fake cart repository: keeps cart lines in a list, like a tiny cart_items table
class FakeCartRepository:
    def __init__(self, restaurant_repo):
        self.lines = []
        self.next_id = 1
        self.restaurant_repo = restaurant_repo

    def get_by_id(self, item_id):
        for line in self.lines:
            if line.id == item_id:
                return line
        return None

    def add(self, line):
        line.id = self.next_id
        self.next_id += 1
        # What relationship() does for real: fill in line.menu_item and line.size
        line.menu_item = self.restaurant_repo.get_menu_item(line.menu_item_id)
        line.size = next((s for s in line.menu_item.sizes if s.id == line.size_id), None)
        self.lines.append(line)
        return line

    def update(self, line):
        return line                  # the object is already changed in the list

    def delete(self, line):
        self.lines.remove(line)

    def get_lines(self, user_id):
        return [line for line in self.lines if line.user_id == user_id]

    # commit is ignored here: a list has no transactions (the real one uses it, #41 part 2)
    def clear(self, user_id, commit=True):
        self.lines = [line for line in self.lines if line.user_id != user_id]


# Helper: a fresh service with empty fakes, at Monday noon
def make_service():
    restaurant_repo = FakeRestaurantRepository()
    return CartService(FakeCartRepository(restaurant_repo), restaurant_repo, now=MONDAY_NOON)


# Rules 5 and 7: add a dish, add it again -> one line with quantity 2 and the right total
def test_add_dish_twice_adds_to_quantity():
    service = make_service()
    service.add_item(user_id=1, data=CartAdd(menu_item_id=1))
    cart = service.add_item(user_id=1, data=CartAdd(menu_item_id=1))
    assert len(cart.lines) == 1
    assert cart.lines[0].quantity == 2
    assert cart.total == 10.98             # 2 x £5.49
    assert cart.item_count == 2
    assert cart.restaurant_name == "Wrap Rapid"


# Rule 6: change a quantity, then 0 removes the line
def test_change_quantity_and_zero_removes():
    service = make_service()
    line_id = service.add_item(1, CartAdd(menu_item_id=1)).lines[0].id
    cart = service.change_quantity(1, line_id, 3)
    assert cart.lines[0].quantity == 3
    cart = service.change_quantity(1, line_id, 0)
    assert cart.lines == []
    assert cart.restaurant_id is None


# Rule 6: remove a dish
def test_remove_line():
    service = make_service()
    line_id = service.add_item(1, CartAdd(menu_item_id=1)).lines[0].id
    assert service.remove_line(1, line_id).lines == []


# Rule 6: someone else's cart line counts as "not found"
def test_cannot_change_another_customers_line():
    service = make_service()
    line_id = service.add_item(1, CartAdd(menu_item_id=1)).lines[0].id
    with pytest.raises(CartNotFoundError):
        service.change_quantity(2, line_id, 5)     # user 2 tries user 1's line


# Rule 4: a dish from another restaurant -> OtherRestaurantError (router -> 409)
def test_second_restaurant_is_refused():
    service = make_service()
    service.add_item(1, CartAdd(menu_item_id=1))                      # Wrap Rapid
    with pytest.raises(OtherRestaurantError, match="Wrap Rapid"):
        service.add_item(1, CartAdd(menu_item_id=3, size_id=10))      # Smoothie Spot


# "Yes, start a new cart": clear, then the other restaurant's dish can be added
def test_clear_then_add_from_new_restaurant():
    service = make_service()
    service.add_item(1, CartAdd(menu_item_id=1))
    service.clear(1)
    cart = service.add_item(1, CartAdd(menu_item_id=3, size_id=10))
    assert cart.restaurant_name == "Smoothie Spot"


# Rule 3 (#53): a dish with sizes needs a size; each size has its own price;
# the same dish in two sizes is two separate lines
def test_sizes_need_a_size_and_are_separate_lines():
    service = make_service()
    with pytest.raises(CannotAddError, match="choose a size"):
        service.add_item(1, CartAdd(menu_item_id=3))
    service.add_item(1, CartAdd(menu_item_id=3, size_id=10))          # Small £3.99
    cart = service.add_item(1, CartAdd(menu_item_id=3, size_id=11))   # Large £5.49
    assert [(line.size_name, line.unit_price) for line in cart.lines] == [("Small", 3.99), ("Large", 5.49)]
    assert cart.total == 9.48


# Rule 3 (#53): a size from another dish, or a size for a one-size dish, is refused
def test_wrong_size_is_refused():
    service = make_service()
    with pytest.raises(CannotAddError):
        service.add_item(1, CartAdd(menu_item_id=3, size_id=99))
    with pytest.raises(CannotAddError):
        service.add_item(1, CartAdd(menu_item_id=1, size_id=10))


# Rules 1 and 2: unknown dish, sold-out dish, closed restaurant
def test_unknown_sold_out_and_closed():
    service = make_service()
    with pytest.raises(CartNotFoundError):
        service.add_item(1, CartAdd(menu_item_id=999))
    with pytest.raises(CannotAddError, match="sold out"):
        service.add_item(1, CartAdd(menu_item_id=2))
    with pytest.raises(CannotAddError, match="closed"):
        service.add_item(1, CartAdd(menu_item_id=4))     # Crunch Corner opens at 17:00


# Rule 5: no more than 20 of one dish
def test_quantity_limit():
    service = make_service()
    service.add_item(1, CartAdd(menu_item_id=1, quantity=20))
    with pytest.raises(CannotAddError, match="up to 20"):
        service.add_item(1, CartAdd(menu_item_id=1))
