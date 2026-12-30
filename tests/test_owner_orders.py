# test_owner_orders.py (owner orders, read-only)
# Tests the restaurant owner's Orders tab: OwnerService.my_orders (Rules 15-17) and
# GET /api/owner/orders. No database: fake restaurants + fake orders.

from datetime import datetime, timedelta, timezone
from decimal import Decimal
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.models.restaurant import APPROVED, Restaurant
from app.restaurant.router import get_owner_service
from app.restaurant.service import NotYourRestaurantError, OwnerRestaurantNotFoundError, OwnerService
from app.security import create_access_token
from tests.test_owner_restaurants import AMY, SAM, FakeOwnerRestaurants, FakePostcodes


# A pretend orders table: does the same filtering as OrderRepository.list_for_restaurants
class FakeOwnerOrders:
    def __init__(self, orders):
        self.orders = orders
        self.asked_since = None

    def list_for_restaurants(self, restaurant_ids, since):
        self.asked_since = since
        found = [o for o in self.orders
                 if o.restaurant_id in restaurant_ids and o.status != "pending" and o.paid_at >= since]
        return sorted(found, key=lambda o: o.paid_at, reverse=True)


def make_order(order_id, restaurant, status="preparing", minutes_ago=5):
    paid = datetime.now(timezone.utc) - timedelta(minutes=minutes_ago)
    return SimpleNamespace(
        id=order_id, restaurant_id=restaurant.id, restaurant=restaurant, status=status,
        paid_at=paid, ready_at=paid + timedelta(minutes=8), pickup_at=paid + timedelta(minutes=13),
        cancelled_at=None, items_subtotal=Decimal("11.98"), delivery_postcode="IG1 4SF",
        delivery_address_line="1 Secret Street", phone="07123456789",
        items=[SimpleNamespace(name="Chicken Tikka Wrap", size_name="Large", quantity=2, prep_minutes=8)])


def make_service():
    restaurants = FakeOwnerRestaurants()
    sams = restaurants.add(Restaurant(name="Sam's Kitchen", owner_id=SAM, status=APPROVED))
    sams_2 = restaurants.add(Restaurant(name="Sam's Kitchen 2", owner_id=SAM, status=APPROVED))
    amys = restaurants.add(Restaurant(name="Amy's Pizza", owner_id=AMY, status=APPROVED))
    orders = FakeOwnerOrders([
        make_order(1, sams, minutes_ago=10),
        make_order(2, sams_2, status="cancelled", minutes_ago=3),
        make_order(3, amys),
        make_order(4, sams, status="pending", minutes_ago=1),          # started, never paid
    ])
    service = OwnerService(restaurants, FakePostcodes(), order_repo=orders)
    return service, orders, sams, amys


# Rule 15: Sam sees the orders of both HIS restaurants, never Amy's
# Rule 16: paid ones only (no "pending"), newest first, cancelled kept
def test_owner_sees_only_own_paid_orders_newest_first():
    service, _, _, _ = make_service()
    result = service.my_orders(SAM)
    assert [o.order_number for o in result.orders] == ["ST-10002", "ST-10001"]
    assert result.orders[0].status == "cancelled"
    assert result.orders[1].items[0].name == "Chicken Tikka Wrap"


# Rule 16: "today" = since midnight UK time
def test_orders_from_midnight_uk():
    service, orders, _, _ = make_service()
    service.my_orders(SAM)
    since = orders.asked_since
    assert (since.hour, since.minute, str(since.tzinfo)) == (0, 0, "Europe/London")


# Rule 15: one restaurant only; someone else's -> refused, missing -> not found
def test_one_restaurant_filter():
    service, _, sams, amys = make_service()
    assert [o.id for o in service.my_orders(SAM, sams.id).orders] == [1]
    with pytest.raises(NotYourRestaurantError):
        service.my_orders(SAM, amys.id)
    with pytest.raises(OwnerRestaurantNotFoundError):
        service.my_orders(SAM, 99)


# Rule 17: no customer address or phone, only the postcode area
def test_no_customer_details():
    service, _, _, _ = make_service()
    order = service.my_orders(SAM).orders[0].model_dump()
    assert order["delivery_area"] == "IG1"
    assert "1 Secret Street" not in str(order) and "07123456789" not in str(order)


def test_owner_orders_route():
    service, _, _, amys = make_service()
    app.dependency_overrides[get_owner_service] = lambda: service
    try:
        client = TestClient(app)
        sam = {"Authorization": f"Bearer {create_access_token(SAM, 'restaurant_owner')}"}
        body = client.get("/api/owner/orders", headers=sam).json()
        assert len(body["orders"]) == 2 and "server_time" in body
        assert client.get(f"/api/owner/orders?restaurant_id={amys.id}", headers=sam).status_code == 403
        customer = {"Authorization": f"Bearer {create_access_token(1, 'customer')}"}
        assert client.get("/api/owner/orders", headers=customer).status_code == 403
    finally:
        app.dependency_overrides.clear()
