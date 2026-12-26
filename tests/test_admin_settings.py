# test_admin_settings.py (#48)
# Tests the admin changing the platform fees (markup %, delivery fee, surcharge).
# No database: fake repositories. The checkout and menu fakes are reused from their own tests.

from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from app.admin.router import get_admin_service
from app.admin.schemas import SettingsIn
from app.admin.service import AdminService
from app.csrf import make_csrf_token
from app.main import app
from app.schemas.cart import CartAdd
from app.security import create_access_token
from app.services.restaurant_service import RestaurantService
from tests.test_checkout import DETAILS
from tests.test_checkout import make_service as make_checkout_service
from tests.test_menu import FakeRestaurantRepository as FakeMenuRepository


# A pretend platform_settings table with its ONE row (5% markup, £1.49 delivery, surcharge off)
class FakeSettingsRepo:
    def __init__(self):
        self.row = SimpleNamespace(service_fee_percent=5, delivery_fee=1.49, surcharge_on=False,
                                   surcharge_amount=0.50, surcharge_label="Rain surcharge",
                                   demo_speed=1)
        self.saved = 0           # how many times update() was called

    def get(self):
        return self.row

    def update(self, settings):
        self.saved += 1
        return settings


def new_settings(**changes) -> SettingsIn:
    values = dict(service_fee_percent=8, delivery_fee=1.99, surcharge_on=True,
                  surcharge_amount=0.75, surcharge_label="Busy time")
    values.update(changes)
    return SettingsIn(**values)


# Rule 5: the admin sees the settings as they are saved
def test_admin_sees_settings():
    service = AdminService(restaurant_repo=None, settings_repo=FakeSettingsRepo())
    settings = service.get_settings()
    assert settings.service_fee_percent == 5
    assert settings.delivery_fee == 1.49
    assert settings.surcharge_on is False


# Rule 6 + checkout Rule 4: the admin changes the markup, and the NEXT checkout uses it
def test_admin_changes_markup_and_checkout_uses_it():
    checkout, cart = make_checkout_service()
    settings_repo = FakeSettingsRepo()
    checkout.settings_repo = settings_repo                         # checkout reads the same row
    AdminService(None, settings_repo).update_settings(new_settings())
    assert settings_repo.saved == 1

    cart.add_item(1, CartAdd(menu_item_id=1, quantity=2))          # 2 x £5.49 = £10.98
    breakup = checkout.get_quote(1).breakup
    assert breakup.service_fee_percent == 8
    assert breakup.service_fee == 0.88                             # 8% of 10.98 = 0.8784 -> 0.88
    assert breakup.delivery_fee == 1.99                            # Rule 20: the admin's fee
    assert breakup.surcharge == 0.75
    assert breakup.surcharge_label == "Busy time"
    assert breakup.total == 14.60                                  # 10.98 + 0.88 + 1.99 + 0.75


# Rule 21: an order keeps what it was charged, even after the admin changes the settings
def test_old_order_keeps_its_amounts():
    checkout, cart = make_checkout_service()
    settings_repo = FakeSettingsRepo()
    checkout.settings_repo = settings_repo
    cart.add_item(1, CartAdd(menu_item_id=1, quantity=2))
    placed = checkout.place_order(1, DETAILS)                      # charged at 5% and £1.49

    AdminService(None, settings_repo).update_settings(new_settings(service_fee_percent=10))
    again = checkout.get_order(1, placed.id)
    assert again.breakup.service_fee_percent == 5                  # the order's own %
    assert again.breakup.service_fee == 0.55
    assert again.breakup.delivery_fee == 1.49
    assert again.breakup.total == placed.breakup.total


# Restaurant Rule 21: tiles and menus show the admin's delivery fee (what checkout charges)
def test_tiles_show_admin_delivery_fee():
    settings_repo = FakeSettingsRepo()
    settings_repo.row.delivery_fee = 0.99
    cards = RestaurantService(FakeMenuRepository(), settings_repo=settings_repo).list_restaurants()
    assert {card.delivery_fee for card in cards} == {0.99}


# #48 limits: markup 0-50%, no negative fees, the surcharge needs a name
@pytest.mark.parametrize("changes", [
    {"service_fee_percent": 60},
    {"service_fee_percent": -1},
    {"delivery_fee": -0.50},
    {"surcharge_amount": -1},
    {"surcharge_label": "  "},
])
def test_invalid_values_are_rejected(changes):
    with pytest.raises(ValueError):
        new_settings(**changes)


# --- Through the real routes ---

@pytest.fixture
def client():
    settings_repo = FakeSettingsRepo()
    app.dependency_overrides[get_admin_service] = lambda: AdminService(None, settings_repo)
    yield TestClient(app)
    app.dependency_overrides.clear()


def headers(role, user_id=1):
    return {"Authorization": f"Bearer {create_access_token(user_id, role)}", "X-CSRF-Token": make_csrf_token()}


BODY = {"service_fee_percent": 8, "delivery_fee": 1.99, "surcharge_on": True,
        "surcharge_amount": 0.75, "surcharge_label": "Busy time"}


# A customer or an owner gets 403: they can neither see nor change the fees
def test_customer_and_owner_get_403(client):
    for role in ("customer", "restaurant_owner"):
        assert client.get("/api/admin/settings", headers=headers(role)).status_code == 403
        assert client.put("/api/admin/settings", json=BODY, headers=headers(role)).status_code == 403


# The admin: change the settings, read them back; an invalid value -> 422 and nothing changes
def test_admin_settings_routes(client):
    saved = client.put("/api/admin/settings", json=BODY, headers=headers("admin"))
    assert saved.status_code == 200
    assert saved.json() == BODY
    too_high = client.put("/api/admin/settings", json={**BODY, "service_fee_percent": 51},
                          headers=headers("admin"))
    assert too_high.status_code == 422
    assert client.get("/api/admin/settings", headers=headers("admin")).json() == BODY


# The change needs the CSRF token like every other admin change (#12)
def test_settings_change_needs_csrf(client):
    no_csrf = {"Authorization": f"Bearer {create_access_token(1, 'admin')}"}
    assert client.put("/api/admin/settings", json=BODY, headers=no_csrf).status_code == 403
