# test_checkout.py
# Tests the CheckoutService RULES (#41) using FAKE repositories (no PostgreSQL)
# and a FAKE Stripe client (no internet, no Stripe key).
# It reuses the fake restaurants, dishes and cart from test_cart.py.

from datetime import datetime
from types import SimpleNamespace

import pytest

from app.schemas.cart import CartAdd
from app.schemas.order import DeliveryDetails
from app.services.cart_service import CartService
from app.services.checkout_service import (CheckoutError, CheckoutService, OrderNotFoundError,
                                           PaymentFailedError)
from tests.test_cart import MONDAY_NOON, FakeCartRepository, FakeRestaurantRepository


# Fake platform_settings row: 5% service fee, rain surcharge switched off
class FakeSettingsRepository:
    def __init__(self):
        self.row = SimpleNamespace(service_fee_percent=5, surcharge_on=False,
                                   surcharge_amount=0.50, surcharge_label="Rain surcharge")

    def get(self):
        return self.row


# Fake users table with one customer who has filled in their profile
class FakeUserRepository:
    def get_by_id(self, item_id):
        return SimpleNamespace(id=item_id, address_line="Flat 3, 18 Example Street",
                               city="London", postcode="E1 6AN", phone="07700900123")


# Fake orders table. Like a real transaction, it only keeps the order if
# EVERY line is fine; fail_on_line makes it break halfway through on purpose.
class FakeOrderRepository:
    def __init__(self, fail_on_line=None):
        self.orders = []
        self.fail_on_line = fail_on_line

    def create_with_items(self, order, items, payment=None):
        saved_lines = []
        for number, item in enumerate(items, start=1):
            if number == self.fail_on_line:
                raise RuntimeError("database error halfway")   # nothing below runs
            saved_lines.append(item)
        order.id = len(self.orders) + 1
        order.items = saved_lines
        order.payments = [payment] if payment is not None else []
        order.created_at = datetime(2026, 12, 15, 12, 0)
        self.orders.append(order)                              # only saved if all lines worked
        return order

    def get_by_id(self, item_id):
        return next((order for order in self.orders if order.id == item_id), None)

    def mark_paid(self, order, payment):
        order.status = "paid"
        payment.status = "succeeded"
        return order

    def mark_payment_failed(self, payment):
        payment.status = "failed"


# Fake Stripe. "status" is what Stripe will say when we ask about the payment:
# "succeeded" = the test card worked, "requires_payment_method" = the card was declined.
class FakePaymentClient:
    def __init__(self):
        self.status = "succeeded"
        self.amount_pennies = None       # None = Stripe took exactly what we asked for
        self.created = []                # every amount we asked Stripe for, in pennies

    def create_payment(self, amount_pennies, description):
        self.created.append(amount_pennies)
        return "pi_test_1", "pi_test_1_secret_abc"

    def get_payment(self, payment_id):
        amount = self.amount_pennies if self.amount_pennies is not None else self.created[-1]
        return self.status, amount


# Helper: a fresh service with fakes; Wrap Rapid's delivery fee is £1.49
def make_service(order_repo=None):
    restaurant_repo = FakeRestaurantRepository()
    for restaurant in restaurant_repo.restaurants.values():
        restaurant.delivery_fee = 1.49
    for dish in restaurant_repo.dishes.values():
        dish.prep_minutes = 7
    cart_repo = FakeCartRepository(restaurant_repo)
    service = CheckoutService(cart_repo, restaurant_repo, order_repo or FakeOrderRepository(),
                              FakeSettingsRepository(), FakeUserRepository(), FakePaymentClient(),
                              now=MONDAY_NOON)
    cart = CartService(cart_repo, restaurant_repo, now=MONDAY_NOON)
    return service, cart


DETAILS = DeliveryDetails(address_line="Flat 3, 18 Example Street", city="London",
                          postcode="e1 6an", phone="07700900123")


# Rule 4: price breakup = items + 5% service fee + delivery fee (no surcharge when it's off)
def test_quote_has_price_breakup_and_profile_details():
    service, cart = make_service()
    cart.add_item(1, CartAdd(menu_item_id=1, quantity=2))          # 2 x £5.49 = £10.98
    quote = service.get_quote(1)
    assert quote.breakup.items_subtotal == 10.98
    assert quote.breakup.service_fee == 0.55                       # 5% of 10.98 = 0.549 -> 0.55
    assert quote.breakup.delivery_fee == 1.49
    assert quote.breakup.surcharge == 0
    assert quote.breakup.total == 13.02
    assert quote.postcode == "E1 6AN"                              # filled in from the profile


# Rule 4: the surcharge is added only when it is switched on in platform_settings
def test_surcharge_when_switched_on():
    service, cart = make_service()
    service.settings_repo.row.surcharge_on = True
    cart.add_item(1, CartAdd(menu_item_id=1))
    breakup = service.get_quote(1).breakup
    assert breakup.surcharge == 0.50
    assert breakup.surcharge_label == "Rain surcharge"
    assert breakup.total == 7.75                         # 5.49 + 0.27 + 1.49 + 0.50


# Rules 5 and 6: a good checkout saves a "pending" order with copies of the lines
def test_place_order_saves_pending_order_with_lines():
    service, cart = make_service()
    cart.add_item(1, CartAdd(menu_item_id=3, size_id=11))          # Large smoothie £5.49
    order = service.place_order(1, DETAILS)
    assert order.status == "pending"
    assert order.order_number == "ST-10001"
    assert order.items[0].name == "Berry smoothie"
    assert order.items[0].size_name == "Large"
    assert order.items[0].unit_price == 5.49
    assert order.delivery_postcode == "E1 6AN"
    assert len(service.order_repo.orders) == 1


# Rule 1: an empty cart can't be checked out
def test_empty_cart_cannot_check_out():
    service, _ = make_service()
    with pytest.raises(CheckoutError, match="empty"):
        service.place_order(1, DETAILS)


# Rule 5: a failure halfway saves NOTHING
def test_failure_halfway_saves_nothing():
    service, cart = make_service(FakeOrderRepository(fail_on_line=2))
    cart.add_item(1, CartAdd(menu_item_id=3, size_id=10))          # line 1
    cart.add_item(1, CartAdd(menu_item_id=3, size_id=11))          # line 2 -> breaks
    with pytest.raises(RuntimeError):
        service.place_order(1, DETAILS)
    assert service.order_repo.orders == []                         # no half-saved order
    assert len(cart.get_cart(1).lines) == 2                        # and the cart is kept


# Rule 3: a dish that sold out after it was added stops the checkout
def test_sold_out_dish_stops_checkout():
    service, cart = make_service()
    cart.add_item(1, CartAdd(menu_item_id=1))
    service.restaurant_repo.dishes[1].is_available = False
    with pytest.raises(CheckoutError, match="sold out"):
        service.place_order(1, DETAILS)


# Rules 5 and 8: placing an order asks Stripe for EXACTLY the total (in pennies),
# saves a "pending" payment row with the order, and sends back the client secret
def test_place_order_gets_stripe_payment_ready():
    service, cart = make_service()
    cart.add_item(1, CartAdd(menu_item_id=1, quantity=2))          # total £13.02 (see first test)
    order = service.place_order(1, DETAILS)
    assert service.payment_client.created == [1302]                # £13.02 = 1302 pennies
    assert order.client_secret == "pi_test_1_secret_abc"
    payment = service.order_repo.orders[0].payments[0]
    assert payment.provider_ref == "pi_test_1"
    assert payment.status == "pending"


# Rule 11: Stripe says "succeeded" -> order "paid", payment "succeeded", cart emptied
def test_confirm_payment_marks_paid_and_empties_cart():
    service, cart = make_service()
    cart.add_item(1, CartAdd(menu_item_id=1))
    placed = service.place_order(1, DETAILS)
    order = service.confirm_payment(1, placed.id)
    assert order.status == "paid"
    assert service.order_repo.orders[0].payments[0].status == "succeeded"
    assert cart.get_cart(1).lines == []                            # cart is empty now


# Rule 12: card declined -> 402 error, payment "failed", order still "pending", cart KEPT
def test_failed_payment_keeps_cart_and_pending_order():
    service, cart = make_service()
    cart.add_item(1, CartAdd(menu_item_id=1))
    placed = service.place_order(1, DETAILS)
    service.payment_client.status = "requires_payment_method"      # Stripe: card declined
    with pytest.raises(PaymentFailedError, match="try again"):
        service.confirm_payment(1, placed.id)
    assert service.order_repo.orders[0].status == "pending"
    assert service.order_repo.orders[0].payments[0].status == "failed"
    assert len(cart.get_cart(1).lines) == 1                        # cart kept


# Rule 11: Stripe took LESS than the order total -> not treated as paid
def test_wrong_amount_is_not_paid():
    service, cart = make_service()
    cart.add_item(1, CartAdd(menu_item_id=1))
    placed = service.place_order(1, DETAILS)
    service.payment_client.amount_pennies = 100                    # only £1.00 was taken
    with pytest.raises(PaymentFailedError):
        service.confirm_payment(1, placed.id)


# Rule 9: you can't confirm someone else's order (or one that doesn't exist)
def test_cannot_confirm_another_customers_order():
    service, cart = make_service()
    cart.add_item(1, CartAdd(menu_item_id=1))
    placed = service.place_order(1, DETAILS)
    with pytest.raises(OrderNotFoundError):
        service.confirm_payment(2, placed.id)                      # customer 2 is not the owner
    with pytest.raises(OrderNotFoundError):
        service.confirm_payment(1, 999)                            # no such order


# Rule 10: confirming twice is safe: the second time just sends the paid order back
def test_confirm_twice_is_safe():
    service, cart = make_service()
    cart.add_item(1, CartAdd(menu_item_id=1))
    placed = service.place_order(1, DETAILS)
    service.confirm_payment(1, placed.id)
    service.payment_client.status = "requires_payment_method"      # would fail if asked again
    assert service.confirm_payment(1, placed.id).status == "paid"  # but we don't ask again
