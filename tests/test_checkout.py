# test_checkout.py
# Tests the CheckoutService RULES (#41) using FAKE repositories (no PostgreSQL)
# and a FAKE Stripe client (no internet, no Stripe key).
# It reuses the fake restaurants, dishes and cart from test_cart.py.

from datetime import datetime, timedelta
from types import SimpleNamespace

import pytest

from app.models.rating import Rating      # NEW (#38)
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
                                   surcharge_amount=0.50, surcharge_label="Rain surcharge",
                                   demo_speed=1)                  # 1 = real time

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
        self.restaurant_repo = None      # set by make_service, to fill in order.restaurant

    def create_with_items(self, order, items, payment=None):
        saved_lines = []
        for number, item in enumerate(items, start=1):
            if number == self.fail_on_line:
                raise RuntimeError("database error halfway")   # nothing below runs
            saved_lines.append(item)
        order.id = len(self.orders) + 1
        order.items = saved_lines
        order.payments = [payment] if payment is not None else []
        # What relationship() does for real: fill in order.restaurant
        order.restaurant = self.restaurant_repo.get_by_id(order.restaurant_id)
        order.created_at = datetime(2026, 12, 15, 12, 0)
        self.orders.append(order)                              # only saved if all lines worked
        return order

    def get_by_id(self, item_id):
        return next((order for order in self.orders if order.id == item_id), None)

    def list_for_user(self, user_id):
        mine = [order for order in self.orders if order.user_id == user_id]
        return sorted(mine, key=lambda order: order.id, reverse=True)     # newest first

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


# Fake postcodes.io: every postcode is at the same spot (lat, lng),
# or broken=True pretends postcodes.io is down
class FakePostcodeClient:
    def __init__(self, lat=51.5390, lng=-0.1426, broken=False):
        self.lat, self.lng, self.broken = lat, lng, broken

    def lookup(self, postcode):
        if self.broken:
            raise RuntimeError("postcodes.io is down")
        return self.lat, self.lng, postcode


# Helper: a fresh service with fakes; Wrap Rapid's delivery fee is £1.49.
# Every restaurant is at Camden Town station (51.5390, -0.1426).
def make_service(order_repo=None, postcode_client=None):
    restaurant_repo = FakeRestaurantRepository()
    order_repo = order_repo or FakeOrderRepository()
    order_repo.restaurant_repo = restaurant_repo
    for restaurant in restaurant_repo.restaurants.values():
        restaurant.delivery_fee = 1.49
        restaurant.latitude, restaurant.longitude = 51.5390, -0.1426
        restaurant.delivery_radius_miles = 3
    for dish in restaurant_repo.dishes.values():
        dish.prep_minutes = 7
    cart_repo = FakeCartRepository(restaurant_repo)
    service = CheckoutService(cart_repo, restaurant_repo, order_repo,
                              FakeSettingsRepository(), FakeUserRepository(), FakePaymentClient(),
                              now=MONDAY_NOON, postcode_client=postcode_client)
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


# Helper: put 1 dish in the cart, place the order and pay it. Returns the paid order.
def place_and_pay(service, cart, user_id=1):
    cart.add_item(user_id, CartAdd(menu_item_id=1))
    placed = service.place_order(user_id, DETAILS)
    return service.confirm_payment(user_id, placed.id)


# Rule 13: no postcode lookup -> prep 7 + pickup 5 + standard travel 10 = 22 minutes after paying
def test_paid_order_gets_delivery_estimate():
    service, cart = make_service()
    order = place_and_pay(service, cart)
    assert order.paid_at == MONDAY_NOON
    assert order.ready_at == MONDAY_NOON + timedelta(minutes=7)        # longest prep
    assert order.pickup_at == MONDAY_NOON + timedelta(minutes=12)      # + 5 pickup
    assert order.estimated_delivery_at == MONDAY_NOON + timedelta(minutes=22)


# Rule 13: travel time from the real distance. ~0.6 miles away -> 5 min (the minimum): 7 + 5 + 5 = 17
def test_estimate_uses_distance_to_postcode():
    service, cart = make_service(postcode_client=FakePostcodeClient(lat=51.5470, lng=-0.1426))
    order = place_and_pay(service, cart)
    assert order.estimated_delivery_at == MONDAY_NOON + timedelta(minutes=17)


# Rule 13: postcodes.io down -> the payment still works, with the standard travel time
def test_postcode_lookup_down_still_pays():
    service, cart = make_service(postcode_client=FakePostcodeClient(broken=True))
    order = place_and_pay(service, cart)
    assert order.status == "paid"
    assert order.estimated_delivery_at == MONDAY_NOON + timedelta(minutes=22)


# Rule 13: demo speed 10 -> 22 minutes play out in 2.2 minutes
def test_demo_speed_makes_the_clock_faster():
    service, cart = make_service()
    service.settings_repo.row.demo_speed = 10
    order = place_and_pay(service, cart)
    assert order.estimated_delivery_at == MONDAY_NOON + timedelta(minutes=2.2)
    assert order.ready_at == MONDAY_NOON + timedelta(minutes=0.7)      # steps sped up too


# Rule 12/13: a failed payment never starts the countdown
def test_failed_payment_has_no_estimate():
    service, cart = make_service()
    cart.add_item(1, CartAdd(menu_item_id=1))
    placed = service.place_order(1, DETAILS)
    service.payment_client.status = "requires_payment_method"
    with pytest.raises(PaymentFailedError):
        service.confirm_payment(1, placed.id)
    order = service.get_order(1, placed.id)
    assert order.estimated_delivery_at is None
    assert order.payment_status == "failed"


# Rule 14: My orders = only MY orders, newest first
def test_my_orders_newest_first_and_only_mine():
    service, cart = make_service()
    place_and_pay(service, cart, user_id=1)                        # order 1
    place_and_pay(service, cart, user_id=2)                        # order 2 (someone else)
    place_and_pay(service, cart, user_id=1)                        # order 3
    orders = service.list_orders(1)
    assert [order.order_number for order in orders] == ["ST-10003", "ST-10001"]
    assert orders[0].restaurant_name == "Wrap Rapid"
    assert orders[0].status == "paid"


# Rule 15: opening someone else's order (or one that doesn't exist) -> not found
def test_cannot_open_someone_elses_order():
    service, cart = make_service()
    paid = place_and_pay(service, cart, user_id=1)
    assert service.get_order(1, paid.id).order_number == "ST-10001"
    with pytest.raises(OrderNotFoundError):
        service.get_order(2, paid.id)
    with pytest.raises(OrderNotFoundError):
        service.get_order(1, 999)


# Rule 16: a delivery postcode outside the restaurant's radius is refused, and nothing is saved
def test_postcode_outside_radius_is_refused():
    # Ilford is about 9.5 miles from Camden; the radius is 3 miles
    service, cart = make_service(postcode_client=FakePostcodeClient(lat=51.5617, lng=0.0822))
    cart.add_item(1, CartAdd(menu_item_id=1))
    with pytest.raises(CheckoutError, match="doesn't deliver to"):
        service.place_order(1, DETAILS)
    assert service.order_repo.orders == []
    assert service.payment_client.created == []          # Stripe was never asked


# Rule 16: postcodes.io down -> we can't check the distance, so the order still goes through
def test_radius_check_skipped_when_postcodes_down():
    service, cart = make_service(postcode_client=FakePostcodeClient(broken=True))
    cart.add_item(1, CartAdd(menu_item_id=1))
    assert service.place_order(1, DETAILS).status == "pending"


# Rule 13: the step times are SAVED at payment, so changing the demo speed later doesn't move them
def test_step_times_saved_at_payment():
    service, cart = make_service()
    order = place_and_pay(service, cart)
    service.settings_repo.row.demo_speed = 10                      # changed AFTER paying
    again = service.get_order(1, order.id)
    assert again.ready_at == MONDAY_NOON + timedelta(minutes=7)
    assert again.estimated_delivery_at == MONDAY_NOON + timedelta(minutes=22)


# NEW (#54): the "How we worked it out" box: no postcode lookup -> prep 7 + pickup 5 + ride 10
def test_paid_order_shows_how_the_time_was_worked_out():
    service, cart = make_service()
    order = place_and_pay(service, cart)
    working = order.working
    assert working.longest_prep_minutes == 7
    assert working.longest_prep_dish == service.order_repo.orders[0].items[0].name
    assert working.pickup_minutes == 5
    assert working.ride_miles is None                  # postcode not looked up in this test
    assert working.ride_minutes == 10
    assert working.total_minutes == 22


# NEW (#54): with a postcode lookup the ride uses the real miles (saved on the order)
def test_working_uses_saved_miles():
    # 0.5 miles north of Camden Town station (each 0.01 degree of latitude is ~0.69 miles)
    service, cart = make_service(postcode_client=FakePostcodeClient(51.5462, -0.1426))
    order = place_and_pay(service, cart)
    assert order.working.ride_miles == 0.5
    assert order.working.ride_minutes == 5             # 0.5 x 4 = 2, but at least 5


# Rule 18 (#54): the promise shown to the customer = real arrival + 2 minute buffer.
# The rider still arrives at estimated_delivery_at, so the order lands 2 minutes early.
def test_promise_adds_two_minute_buffer():
    service, cart = make_service()
    order = place_and_pay(service, cart)
    assert order.estimated_delivery_at == MONDAY_NOON + timedelta(minutes=22)   # real arrival
    assert order.promised_at == MONDAY_NOON + timedelta(minutes=24)             # + 2 buffer
    assert order.working.buffer_minutes == 2
    assert order.working.promise_minutes == 24


# Rule 18: the buffer is sped up by the demo speed too (2 minutes / 10 = 12 seconds)
def test_buffer_follows_demo_speed():
    service, cart = make_service()
    service.settings_repo.row.demo_speed = 10
    order = place_and_pay(service, cart)
    assert order.promised_at == MONDAY_NOON + timedelta(minutes=2.4)
    assert service.list_orders(1)[0].promised_at == order.promised_at        # My orders too


# Rule 19 (frontend #7): before paying, the estimate uses the same recipe as the countdown.
# No postcode lookup -> prep 7 + pickup 5 + standard travel 10 + buffer 2 = 24 minutes
def test_estimate_before_paying_matches_the_promise():
    service, cart = make_service()
    cart.add_item(1, CartAdd(menu_item_id=1))
    estimate = service.estimate(1, "NW1 8AH")
    assert estimate.minutes == 24
    assert estimate.miles is None
    assert estimate.delivers is True
    order = place_and_pay(service, cart)          # after paying, the promise is the same 24 minutes
    assert order.working.promise_minutes == estimate.minutes


# Rule 19: about 0.6 miles away -> 7 + 5 + 5 (minimum ride) + 2 = 19 minutes
def test_estimate_uses_distance_to_typed_postcode():
    service, cart = make_service(postcode_client=FakePostcodeClient(lat=51.5470, lng=-0.1426))
    cart.add_item(1, CartAdd(menu_item_id=1))
    estimate = service.estimate(1, "NW1 8AH")
    assert estimate.minutes == 19
    assert estimate.miles == 0.6


# Rule 19 + Rule 16: a postcode outside the restaurant's area says delivers = False
def test_estimate_warns_outside_delivery_area():
    service, cart = make_service(postcode_client=FakePostcodeClient(lat=51.5617, lng=0.0822))
    cart.add_item(1, CartAdd(menu_item_id=1))
    assert service.estimate(1, "IG1 4SF").delivers is False


# Rule 19 + Rule 1: no estimate for an empty cart
def test_no_estimate_for_empty_cart():
    service, _ = make_service()
    with pytest.raises(CheckoutError, match="empty"):
        service.estimate(1, "NW1 8AH")


# NEW (#38): My orders shows my stars for a rated order, None for one not rated yet
def test_my_orders_shows_my_stars():
    service, cart = make_service()
    order = place_and_pay(service, cart)
    assert service.list_orders(1)[0].my_stars is None
    service.order_repo.get_by_id(order.id).rating = Rating(stars=4)
    assert service.list_orders(1)[0].my_stars == 4
