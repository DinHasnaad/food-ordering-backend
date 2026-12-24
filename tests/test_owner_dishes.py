# test_owner_dishes.py (#45)
# Tests a restaurant owner managing the dishes of THEIR OWN restaurant.
# No database: a fake repository (a list of restaurants and a list of dishes).

from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from app.csrf import make_csrf_token
from app.main import app
from app.models.menu_item import MenuItem, is_live_dish
from app.models.restaurant import APPROVED, PENDING, REJECTED, REMOVED, Restaurant
from app.restaurant.router import get_owner_service
from app.restaurant.schemas import DishIn
from app.restaurant.service import DishNotFoundError, NotYourRestaurantError, OwnerService
from app.schemas.cart import CartAdd
from app.security import create_access_token
from app.services.cart_service import CartNotFoundError, CartService

SAM, AMY = 10, 20          # two owners' user ids


# A pretend database with the same methods as RestaurantRepository that the owner service uses
class FakeOwnerDishes:
    def __init__(self):
        self.restaurants = [Restaurant(id=1, name="Sam's Kitchen", owner_id=SAM, status=APPROVED),
                            Restaurant(id=2, name="Amy's Pizza", owner_id=AMY, status=APPROVED)]
        self.dishes = []

    def get_by_id(self, item_id):
        return next((r for r in self.restaurants if r.id == item_id), None)

    def list_owner_dishes(self, restaurant_id):
        return [d for d in self.dishes if d.restaurant_id == restaurant_id and d.status != REMOVED]

    # The fake allergens table: a simple object with a name, like an Allergen row
    def get_allergens(self, names):
        return [SimpleNamespace(name=name) for name in names]

    def add_dish(self, dish):
        dish.id = len(self.dishes) + 1
        self.dishes.append(dish)
        return dish

    def update_dish(self, dish):
        return dish


def new_dish(**changes) -> DishIn:
    data = {"name": "Chicken Wrap", "description": "Grilled chicken, salad, garlic sauce",
            "section": "Mains", "price": "8.50", "diet_type": "non_veg", "halal_status": "halal",
            "prep_minutes": 6, "allergens": ["cereals containing gluten", "eggs"]}
    data.update(changes)
    return DishIn(**data)


def make_service():
    repo = FakeOwnerDishes()
    return OwnerService(repo, postcode_client=None), repo


# Rule 8: the owner adds a dish and it starts PENDING (customers can't see it)
def test_owner_adds_dish_as_pending():
    service, _ = make_service()
    dish = service.add_dish(SAM, 1, new_dish())
    assert dish.status == PENDING
    assert is_live_dish(dish) is False
    assert str(dish.price) == "8.50"
    assert [a.name for a in dish.allergens] == ["cereals containing gluten", "eggs"]


# Price must be more than 0
def test_invalid_price_is_refused():
    with pytest.raises(ValueError):
        new_dish(price="0")
    with pytest.raises(ValueError):
        new_dish(price="-2.00")


# Prep time 1 to 10 minutes, and only the 14 UK allergens and the known sections/diets
def test_bad_dish_details_are_refused():
    with pytest.raises(ValueError):
        new_dish(prep_minutes=0)
    with pytest.raises(ValueError):
        new_dish(prep_minutes=45)
    with pytest.raises(ValueError):
        new_dish(allergens=["chocolate"])
    with pytest.raises(ValueError):
        new_dish(section="Snacks")
    with pytest.raises(ValueError):
        new_dish(diet_type="keto")


# Rule 7: another owner can't add, see or change dishes of Sam's restaurant
def test_other_owner_gets_refused():
    service, _ = make_service()
    dish = service.add_dish(SAM, 1, new_dish())
    with pytest.raises(NotYourRestaurantError):
        service.add_dish(AMY, 1, new_dish())
    with pytest.raises(NotYourRestaurantError):
        service.my_dishes(AMY, 1)
    with pytest.raises(NotYourRestaurantError):
        service.edit_dish(AMY, 1, dish.id, new_dish(price="0.99"))


# Rule 9: a dish id from ANOTHER restaurant is "not found" through this restaurant
def test_dish_must_belong_to_the_restaurant():
    service, repo = make_service()
    repo.restaurants.append(Restaurant(id=3, name="Sam's Kitchen Barking", owner_id=SAM, status=APPROVED))
    dish = service.add_dish(SAM, 1, new_dish())
    with pytest.raises(DishNotFoundError):
        service.edit_dish(SAM, 3, dish.id, new_dish())


# Rule 10: editing sends the dish back to pending and clears an old rejection reason
def test_edit_sends_dish_back_to_pending():
    service, _ = make_service()
    dish = service.add_dish(SAM, 1, new_dish())
    dish.status, dish.rejection_reason = REJECTED, "Please list the allergens"
    edited = service.edit_dish(SAM, 1, dish.id, new_dish(price="9.00", allergens=["milk"]))
    assert edited.status == PENDING
    assert edited.rejection_reason is None
    assert str(edited.price) == "9.00"
    assert [a.name for a in edited.allergens] == ["milk"]


# Rule 11: "sold out" does NOT send an approved dish back to the admin
def test_sold_out_keeps_dish_live():
    service, _ = make_service()
    dish = service.add_dish(SAM, 1, new_dish())
    dish.status = APPROVED                        # pretend the admin approved it
    service.set_availability(SAM, 1, dish.id, False)
    assert dish.is_available is False
    assert dish.status == APPROVED


# Rule 12: remove = status "removed" (kept for old orders), gone from the owner's list
def test_remove_hides_the_dish():
    service, repo = make_service()
    dish = service.add_dish(SAM, 1, new_dish())
    service.remove_dish(SAM, 1, dish.id)
    assert repo.dishes[0].status == REMOVED
    assert service.my_dishes(SAM, 1) == []
    with pytest.raises(DishNotFoundError):
        service.edit_dish(SAM, 1, dish.id, new_dish())


# Customers can't put a pending dish in their cart: it counts as "not found"
def test_customer_cannot_add_pending_dish_to_cart():
    pending = MenuItem(id=5, restaurant_id=1, name="Chicken Wrap", status=PENDING, is_available=True)
    repo = SimpleNamespace(get_menu_item=lambda menu_item_id: pending)
    with pytest.raises(CartNotFoundError):
        CartService(cart_repo=None, restaurant_repo=repo).add_item(1, CartAdd(menu_item_id=5, quantity=1))


# Dishes made in code (sample data) are approved unless they say otherwise
def test_dish_default_status_is_approved():
    assert MenuItem(name="Sample").status == APPROVED


# --- Through the real routes ---

@pytest.fixture
def client():
    service, _ = make_service()
    app.dependency_overrides[get_owner_service] = lambda: service
    yield TestClient(app)
    app.dependency_overrides.clear()


def headers(user_id, role="restaurant_owner"):
    return {"Authorization": f"Bearer {create_access_token(user_id, role)}", "X-CSRF-Token": make_csrf_token()}


BODY = {"name": "Chicken Wrap", "section": "Mains", "price": 8.5, "diet_type": "non_veg",
        "halal_status": "halal", "prep_minutes": 6, "allergens": ["eggs"]}


# The owner adds a dish (201, pending), sees it, marks it sold out; a customer gets 403
def test_owner_dish_routes(client):
    added = client.post("/api/owner/restaurants/1/dishes", json=BODY, headers=headers(SAM))
    assert added.status_code == 201
    assert added.json()["status"] == "pending"
    assert added.json()["allergens"] == ["eggs"]
    dish_id = added.json()["id"]
    mine = client.get("/api/owner/restaurants/1/dishes", headers=headers(SAM)).json()
    assert [d["name"] for d in mine] == ["Chicken Wrap"]
    sold_out = client.patch(f"/api/owner/restaurants/1/dishes/{dish_id}/availability",
                            json={"is_available": False}, headers=headers(SAM))
    assert sold_out.json()["is_available"] is False
    assert client.get("/api/owner/restaurants/1/dishes", headers=headers(1, "customer")).status_code == 403


# Another owner gets 403, a bad price gets 422, an unknown dish gets 404
def test_dish_route_errors(client):
    assert client.post("/api/owner/restaurants/1/dishes", json=BODY, headers=headers(AMY)).status_code == 403
    assert client.post("/api/owner/restaurants/1/dishes", json={**BODY, "price": 0},
                       headers=headers(SAM)).status_code == 422
    assert client.delete("/api/owner/restaurants/1/dishes/999", headers=headers(SAM)).status_code == 404
