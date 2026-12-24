# test_owner_restaurants.py (#44)
# Tests a restaurant owner managing THEIR OWN restaurants, and the "Become a partner" sign up.
# No database and no postcodes.io: fake repository + fake postcode client.

from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from app.csrf import make_csrf_token
from app.main import app
from app.models.restaurant import APPROVED, PENDING, REJECTED, REMOVED, Restaurant, is_live
from app.postcode_client import PostcodeNotFoundError
from app.restaurant.router import get_owner_service
from app.restaurant.schemas import RestaurantIn
from app.restaurant.service import (BadPostcodeError, NotYourRestaurantError, OwnerRestaurantNotFoundError,
                                    OwnerService)
from app.routers.users import get_user_service, signup_limiter
from app.security import create_access_token
from app.services.restaurant_service import RestaurantNotFoundError, RestaurantService
from app.services.user_service import UserService
from tests.test_user_service import FakeUserRepository

SAM, AMY = 10, 20          # two owners' user ids


# A pretend restaurants table: a list, with the same methods as RestaurantRepository
class FakeOwnerRestaurants:
    def __init__(self):
        self.rows = []

    def add(self, restaurant):
        restaurant.id = len(self.rows) + 1
        self.rows.append(restaurant)
        return restaurant

    def update(self, restaurant):
        return restaurant

    def get_by_id(self, item_id):
        return next((r for r in self.rows if r.id == item_id), None)

    def list_by_owner(self, owner_id):
        return [r for r in self.rows if r.owner_id == owner_id and r.status != REMOVED]


# A pretend postcodes.io: knows one postcode, like the real one gives (lat, lng, tidy postcode)
class FakePostcodes:
    def lookup(self, postcode):
        if postcode.upper() == "IG14SF":
            return 51.559, 0.070, "IG1 4SF"
        raise PostcodeNotFoundError(postcode)


def new_restaurant(**changes) -> RestaurantIn:
    data = {"name": "Sam's Kitchen", "cuisine": "Wraps", "description": "Fresh wraps",
            "address_line": "1 High Road", "postcode": "ig1 4sf",
            "opening_hours": {"mon": "11:00-22:00", "sat": "12:00-23:00"},
            "delivery_radius_miles": 2}
    data.update(changes)
    return RestaurantIn(**data)


def make_service():
    repo = FakeOwnerRestaurants()
    return OwnerService(repo, FakePostcodes()), repo


# Rule 3: a new restaurant belongs to its owner and starts PENDING (not live)
def test_owner_adds_restaurant_as_pending():
    service, _ = make_service()
    restaurant = service.add_restaurant(SAM, new_restaurant())
    assert restaurant.owner_id == SAM
    assert restaurant.status == PENDING
    assert is_live(restaurant) is False
    assert restaurant.postcode == "IG1 4SF"                 # tidied by the postcode lookup
    assert (restaurant.latitude, restaurant.longitude) == (51.559, 0.070)


# Rule 3: one owner can have more than one restaurant (branches); Rule 1: only their own
def test_owner_sees_only_own_restaurants():
    service, _ = make_service()
    service.add_restaurant(SAM, new_restaurant(name="Sam's Kitchen Ilford"))
    service.add_restaurant(SAM, new_restaurant(name="Sam's Kitchen Barking"))
    service.add_restaurant(AMY, new_restaurant(name="Amy's Pizza"))
    assert len(service.my_restaurants(SAM)) == 2
    assert [r.name for r in service.my_restaurants(AMY)] == ["Amy's Pizza"]


# Rule 2: an unknown postcode is refused
def test_unknown_postcode_is_refused():
    service, _ = make_service()
    with pytest.raises(BadPostcodeError):
        service.add_restaurant(SAM, new_restaurant(postcode="ZZ99 9ZZ"))


# Rule 4: an owner can't edit or remove someone else's restaurant
def test_owner_cannot_edit_someone_elses_restaurant():
    service, _ = make_service()
    amys = service.add_restaurant(AMY, new_restaurant(name="Amy's Pizza"))
    with pytest.raises(NotYourRestaurantError):
        service.edit_restaurant(SAM, amys.id, new_restaurant(name="Stolen"))
    with pytest.raises(NotYourRestaurantError):
        service.remove_restaurant(SAM, amys.id)


# Rule 5: editing sends it back to pending and clears an old rejection reason
def test_edit_sends_restaurant_back_to_pending():
    service, _ = make_service()
    restaurant = service.add_restaurant(SAM, new_restaurant())
    restaurant.status, restaurant.rejection_reason = REJECTED, "Please add a description"
    edited = service.edit_restaurant(SAM, restaurant.id, new_restaurant(description="Wraps made fresh"))
    assert edited.status == PENDING
    assert edited.rejection_reason is None
    assert edited.description == "Wraps made fresh"


# Rule 6: remove = status "removed" (kept for old orders), and gone from the owner's list
def test_remove_hides_the_restaurant():
    service, repo = make_service()
    restaurant = service.add_restaurant(SAM, new_restaurant())
    service.remove_restaurant(SAM, restaurant.id)
    assert repo.rows[0].status == REMOVED                     # still in the table
    assert service.my_restaurants(SAM) == []
    with pytest.raises(OwnerRestaurantNotFoundError):         # can't edit it any more
        service.edit_restaurant(SAM, restaurant.id, new_restaurant())


# Customers never see a pending restaurant: its menu page gives 404 like a missing one
def test_customer_cannot_open_pending_restaurant():
    pending = Restaurant(id=99, name="Sam's Kitchen", status=PENDING, opening_hours={})
    repo = SimpleNamespace(get_by_id=lambda item_id: pending)
    with pytest.raises(RestaurantNotFoundError):
        RestaurantService(repo).get_menu(99)


# Restaurants made in code (sample data) are approved unless they say otherwise
def test_restaurant_default_status_is_approved():
    assert Restaurant(name="Sample").status == APPROVED


# Opening hours must be real days and look like "11:00-22:00"
def test_bad_opening_hours_are_refused():
    with pytest.raises(ValueError):
        new_restaurant(opening_hours={"funday": "11:00-22:00"})
    with pytest.raises(ValueError):
        new_restaurant(opening_hours={"mon": "11am to 10pm"})


# --- Through the real routes ---

@pytest.fixture
def client():
    service, _ = make_service()
    users = FakeUserRepository()
    app.dependency_overrides[get_owner_service] = lambda: service
    app.dependency_overrides[get_user_service] = lambda: UserService(users)
    signup_limiter.reset()
    yield TestClient(app), users
    app.dependency_overrides.clear()
    signup_limiter.reset()


def headers(user_id, role):
    return {"Authorization": f"Bearer {create_access_token(user_id, role)}", "X-CSRF-Token": make_csrf_token()}


BODY = new_restaurant().model_dump()


# Only a restaurant_owner may use these routes: a customer gets 403
def test_customer_gets_403(client):
    test_client, _ = client
    assert test_client.get("/api/owner/restaurants", headers=headers(1, "customer")).status_code == 403
    assert test_client.post("/api/owner/restaurants", json=BODY, headers=headers(1, "customer")).status_code == 403


# The owner adds a restaurant (201, pending), sees it, and another owner gets 403 editing it
def test_owner_routes(client):
    test_client, _ = client
    added = test_client.post("/api/owner/restaurants", json=BODY, headers=headers(SAM, "restaurant_owner"))
    assert added.status_code == 201
    assert added.json()["status"] == "pending"
    mine = test_client.get("/api/owner/restaurants", headers=headers(SAM, "restaurant_owner")).json()
    assert [r["name"] for r in mine] == ["Sam's Kitchen"]
    restaurant_id = added.json()["id"]
    other = test_client.put(f"/api/owner/restaurants/{restaurant_id}", json=BODY,
                            headers=headers(AMY, "restaurant_owner"))
    assert other.status_code == 403


# "Become a partner": the new account is a restaurant_owner (the browser can't choose the role)
def test_partner_signup_makes_an_owner(client):
    test_client, users = client
    body = {"email": "sam@kitchen.com", "password": "Password123!", "full_name": "Sam",
            "role": "admin"}                                   # an attempt to pick the role: ignored
    response = test_client.post("/api/auth/partner-signup", json=body,
                                headers={"X-CSRF-Token": make_csrf_token()})
    assert response.status_code == 201
    assert response.json()["role"] == "restaurant_owner"
    assert users.users[0].role == "restaurant_owner"
