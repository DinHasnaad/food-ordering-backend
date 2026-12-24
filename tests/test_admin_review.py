# test_admin_review.py (#47)
# Tests the admin approving and rejecting pending restaurants and dishes.
# No database: a fake repository (lists of restaurants and dishes).

import pytest
from fastapi.testclient import TestClient

from app.admin.router import get_admin_service
from app.admin.schemas import RejectIn
from app.admin.service import AdminService, NotPendingError, ReviewNotFoundError
from app.csrf import make_csrf_token
from app.main import app
from app.models.menu_item import MenuItem, is_live_dish
from app.models.restaurant import APPROVED, PENDING, REJECTED, REMOVED, Restaurant, is_live
from app.security import create_access_token

SAM = 10        # an owner's user id


def pending_restaurant(restaurant_id=1, status=PENDING):
    return Restaurant(id=restaurant_id, name="Sam's Kitchen", cuisine="Wraps", description=None,
                      address_line="1 High Road", postcode="IG1 4SF", opening_hours={"mon": "11:00-22:00"},
                      delivery_radius_miles=2, owner_id=SAM, status=status)


def pending_dish(dish_id=1, status=PENDING):
    dish = MenuItem(id=dish_id, restaurant_id=1, name="Chicken Wrap", description=None, section="Mains",
                    price=8.5, diet_type="non_veg", halal_status="halal", prep_minutes=6,
                    is_available=True, status=status)
    dish.allergens = []
    return dish


# A pretend database with the same methods as RestaurantRepository that the admin service uses
class FakeAdminRepo:
    def __init__(self):
        self.restaurants = [pending_restaurant(1), pending_restaurant(2, APPROVED)]
        self.dishes = [pending_dish(1), pending_dish(2, APPROVED)]

    def get_by_id(self, item_id):
        return next((r for r in self.restaurants if r.id == item_id), None)

    def get_dish(self, dish_id):
        return next((d for d in self.dishes if d.id == dish_id), None)

    def list_pending_restaurants(self):
        return [r for r in self.restaurants if r.status == PENDING]

    def list_pending_dishes(self):
        return [(d, "Sam's Kitchen") for d in self.dishes if d.status == PENDING]

    def update(self, restaurant):
        return restaurant

    def update_dish(self, dish):
        return dish


def make_service():
    repo = FakeAdminRepo()
    return AdminService(repo), repo


# Rule 1: the admin sees only what is pending, restaurants AND dishes
def test_admin_sees_pending_list():
    service, _ = make_service()
    pending = service.pending()
    assert [r.id for r in pending.restaurants] == [1]
    assert [(d.id, d.restaurant_name) for d in pending.dishes] == [(1, "Sam's Kitchen")]


# Rule 3: approve -> approved, and customers can now see it
def test_admin_approves_restaurant_and_dish():
    service, repo = make_service()
    assert service.approve_restaurant(1).status == APPROVED
    assert is_live(repo.restaurants[0]) is True
    assert service.approve_dish(1).status == APPROVED
    assert is_live_dish(repo.dishes[0]) is True
    assert service.pending().restaurants == []


# Rule 4: reject -> rejected WITH the reason the owner sees; still not live
def test_admin_rejects_with_reason():
    service, repo = make_service()
    answer = service.reject_dish(1, "Please list the allergens in the garlic sauce")
    assert answer.status == REJECTED
    assert repo.dishes[0].rejection_reason == "Please list the allergens in the garlic sauce"
    assert is_live_dish(repo.dishes[0]) is False
    service.reject_restaurant(1, "Postcode does not match the address")
    assert repo.restaurants[0].status == REJECTED


# A reject needs a real reason (at least 3 letters, spaces don't count)
def test_reject_needs_a_reason():
    with pytest.raises(ValueError):
        RejectIn(reason="   ")
    with pytest.raises(ValueError):
        RejectIn(reason="no")


# Rule 2: only pending things can be reviewed (approved -> 409, missing or removed -> 404)
def test_only_pending_can_be_reviewed():
    service, repo = make_service()
    with pytest.raises(NotPendingError):
        service.approve_restaurant(2)                 # already approved
    with pytest.raises(ReviewNotFoundError):
        service.approve_dish(999)                     # doesn't exist
    repo.restaurants[0].status = REMOVED
    with pytest.raises(ReviewNotFoundError):
        service.reject_restaurant(1, "Too late")       # the owner removed it


# --- Through the real routes ---

@pytest.fixture
def client():
    service, _ = make_service()
    app.dependency_overrides[get_admin_service] = lambda: service
    yield TestClient(app)
    app.dependency_overrides.clear()


def headers(role, user_id=1):
    return {"Authorization": f"Bearer {create_access_token(user_id, role)}", "X-CSRF-Token": make_csrf_token()}


# An owner or a customer gets 403 on every admin route
def test_owner_and_customer_get_403(client):
    for role in ("restaurant_owner", "customer"):
        assert client.get("/api/admin/pending", headers=headers(role)).status_code == 403
        assert client.post("/api/admin/restaurants/1/approve", headers=headers(role)).status_code == 403
        assert client.post("/api/admin/dishes/1/reject", json={"reason": "Not allowed"},
                           headers=headers(role)).status_code == 403


# The admin: pending list, approve a restaurant, reject a dish, then a second approve gets 409
def test_admin_routes(client):
    pending = client.get("/api/admin/pending", headers=headers("admin")).json()
    assert [r["name"] for r in pending["restaurants"]] == ["Sam's Kitchen"]
    assert pending["dishes"][0]["restaurant_name"] == "Sam's Kitchen"
    approved = client.post("/api/admin/restaurants/1/approve", headers=headers("admin"))
    assert approved.json() == {"id": 1, "status": "approved", "rejection_reason": None}
    rejected = client.post("/api/admin/dishes/1/reject", json={"reason": "Photo missing"}, headers=headers("admin"))
    assert rejected.json()["rejection_reason"] == "Photo missing"
    assert client.post("/api/admin/restaurants/1/approve", headers=headers("admin")).status_code == 409
    assert client.post("/api/admin/dishes/2/reject", json={"reason": "x"}, headers=headers("admin")).status_code == 422
