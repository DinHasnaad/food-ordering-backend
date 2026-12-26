# checkout_service.py
# The RULES for checkout (#41): the price breakup, placing an order and paying for it.
# It never touches the database directly; it asks the repositories.
# It never calls Stripe directly either; it asks the payment client (Stripe TEST mode).
#
# The payment journey (part 2):
#   1. POST /api/orders: save a "pending" order + a "pending" payment row, and get a
#      Stripe client secret for the browser.
#   2. The browser's Stripe card box sends the card straight to Stripe (never to us).
#   3. POST /api/orders/{id}/confirm-payment: we ASK STRIPE whether it was paid.
#      Paid -> order "paid" and cart emptied. Not paid -> 402, cart kept, try again.

from datetime import datetime, timedelta, timezone
from decimal import ROUND_HALF_UP, Decimal

from app.models.order import Order, OrderItem, order_number
from app.models.payment import Payment
from app.models.menu_item import is_live_dish  # NEW (#45)
from app.delivery_time import BUFFER_MINUTES, PICKUP_MINUTES, delivery_minutes, travel_minutes
from app.distance import miles_between
from app.opening_hours import open_status, uk_now
from app.schemas.order import (CheckoutQuote, DeliveryDetails, DeliveryEstimate, DeliveryWorking, OrderItemOut,
                               OrderOut, OrderSummary, PlacedOrderOut, PriceBreakup)
from app.services.cart_service import CartService
from app.services.cancel_service import can_cancel, cancel_until   # NEW (#34)
from app.metrics import ORDERS_PAID, PAYMENTS_FAILED                # NEW (#105)

PENNY = Decimal("0.01")


# Rounds to whole pennies, halves going up: 0.805 -> 0.81
def to_pennies(amount: Decimal) -> Decimal:
    return amount.quantize(PENNY, rounding=ROUND_HALF_UP)


# 400: checkout can't go ahead (empty cart, restaurant closed, dish sold out)
class CheckoutError(Exception):
    pass


# 404: no such order, or it belongs to someone else (we don't say which)
class OrderNotFoundError(Exception):
    pass


# 402 Payment Required: Stripe says the money was NOT taken (card declined, not finished...)
class PaymentFailedError(Exception):
    pass


# £13.02 -> 1302 (Stripe counts money in pennies)
def to_stripe_pennies(amount) -> int:
    return int(to_pennies(Decimal(str(amount))) * 100)


class CheckoutService:
    # All the repositories are passed in, so a test can pass fakes instead.
    # "now" can be given by a test; normally None = UK time right now.
    # payment_client talks to Stripe; a test passes a fake one.
    # postcode_client (NEW, #54) finds where the delivery postcode is, for the travel time;
    # None = don't look it up (a test, or postcodes.io not wanted): a standard travel time is used.
    # event_publisher (NEW, #77) sends "order paid" to Kafka; None = don't send (most tests).
    def __init__(self, cart_repo, restaurant_repo, order_repo, settings_repo, user_repo,
                 payment_client, now: datetime | None = None, postcode_client=None,
                 event_publisher=None):
        self.payment_client = payment_client
        self.event_publisher = event_publisher
        self.postcode_client = postcode_client
        self.cart_repo = cart_repo
        self.restaurant_repo = restaurant_repo
        self.order_repo = order_repo
        self.settings_repo = settings_repo
        self.user_repo = user_repo
        self.now = now
        # Reuse the cart rules to build the cart with live prices (no copy of that code here)
        self.cart_service = CartService(cart_repo, restaurant_repo, now)

    # NEW Rule 20 (#48): the delivery fee is the ADMIN's one fee for every restaurant
    # (platform_settings.delivery_fee). getattr(..., None): older test stand-ins have no
    # delivery_fee, so they fall back to the restaurant's own fee.
    def delivery_fee(self, restaurant) -> Decimal:
        fee = getattr(self.settings_repo.get(), "delivery_fee", None)
        return Decimal(str(fee if fee is not None else restaurant.delivery_fee))

    # Rule 4: the price breakup. Fees come from platform_settings, not hard-coded.
    # CHANGED (#48): the admin can change them, so every quote reads the CURRENT settings.
    def price_breakup(self, items_subtotal: Decimal, delivery_fee: Decimal) -> PriceBreakup:
        settings = self.settings_repo.get()
        percent = Decimal(str(settings.service_fee_percent))
        service_fee = to_pennies(items_subtotal * percent / 100)     # e.g. 5% of £16.18 = £0.81
        surcharge = Decimal(str(settings.surcharge_amount)) if settings.surcharge_on else Decimal("0")
        total = items_subtotal + service_fee + delivery_fee + surcharge
        return PriceBreakup(
            items_subtotal=float(items_subtotal),
            service_fee_percent=float(percent),
            service_fee=float(service_fee),
            delivery_fee=float(delivery_fee),
            surcharge=float(surcharge),
            surcharge_label=settings.surcharge_label if settings.surcharge_on else None,
            total=float(total),
        )

    # Rules 1-3: checks shared by the quote and Place order. Returns the cart lines and restaurant.
    def check_cart(self, user_id: int):
        # Rule 1: the cart must not be empty
        lines = self.cart_repo.get_lines(user_id)
        if not lines:
            raise CheckoutError("Your cart is empty")

        # Rule 2: the restaurant must be open right now
        restaurant = self.restaurant_repo.get_by_id(lines[0].menu_item.restaurant_id)
        is_open, _ = open_status(restaurant.opening_hours, self.now or uk_now())
        if not is_open:
            raise CheckoutError(f"{restaurant.name} is closed right now")

        # Rule 3: every dish must still be available
        for line in lines:
            # NEW (#45): the owner may have changed or removed the dish since it went in the cart
            # (a changed dish is "pending" again until the admin approves it)
            if not is_live_dish(line.menu_item):
                raise CheckoutError(f"Sorry, {line.menu_item.name} is no longer on the menu. Please remove it from your cart.")
            if not line.menu_item.is_available:
                raise CheckoutError(f"Sorry, {line.menu_item.name} is sold out. Please remove it from your cart.")
        return lines, restaurant

    # GET /api/checkout: the cart, the price breakup and the profile's address and phone
    def get_quote(self, user_id: int) -> CheckoutQuote:
        lines, restaurant = self.check_cart(user_id)
        cart = self.cart_service.get_cart(user_id)
        breakup = self.price_breakup(Decimal(str(cart.total)), self.delivery_fee(restaurant))   # CHANGED (#48)
        user = self.user_repo.get_by_id(user_id)
        return CheckoutQuote(cart=cart, breakup=breakup,
                             address_line=user.address_line, city=user.city,
                             postcode=user.postcode, phone=user.phone)

    # Rule 19 (frontend #7): "Arrives in about N min" BEFORE paying, for the postcode typed at
    # checkout. Same recipe as the countdown: longest prep + pickup + ride + buffer (Rules 13, 18),
    # in REAL minutes (demo speed only makes the clock run faster after paying).
    # Also says whether the restaurant delivers there (Rule 16), so the page can warn early.
    def estimate(self, user_id: int, postcode: str) -> DeliveryEstimate:
        lines, restaurant = self.check_cart(user_id)
        miles = self.miles_to(restaurant, postcode)          # None -> standard travel time
        minutes = delivery_minutes([line.menu_item.prep_minutes for line in lines], miles)
        delivers = miles is None or miles <= restaurant.delivery_radius_miles
        return DeliveryEstimate(minutes=minutes + BUFFER_MINUTES,
                                miles=round(miles, 1) if miles is not None else None,
                                delivers=delivers)

    # POST /api/orders: turn the cart into an order and get it ready for payment
    def place_order(self, user_id: int, details: DeliveryDetails) -> PlacedOrderOut:
        lines, restaurant = self.check_cart(user_id)

        # Rule 16 (#72): the restaurant must deliver to this postcode (inside its radius).
        # If we can't look the postcode up (postcodes.io down), we let the order through.
        miles = self.miles_to(restaurant, details.postcode)
        if miles is not None and miles > restaurant.delivery_radius_miles:
            raise CheckoutError(f"{restaurant.name} doesn't deliver to {details.postcode} "
                                f"({miles:.1f} miles away). Please choose a restaurant near you.")

        # Copy each cart line into an order line, with today's price (Rule 7: the order keeps it)
        items = []
        items_subtotal = Decimal("0")
        for line in lines:
            unit_price = Decimal(str(line.size.price if line.size is not None else line.menu_item.price))
            line_total = unit_price * line.quantity
            items_subtotal += line_total
            items.append(OrderItem(
                menu_item_id=line.menu_item_id,
                name=line.menu_item.name,
                size_name=line.size.name if line.size is not None else None,
                unit_price=unit_price,
                quantity=line.quantity,
                line_total=line_total,
                prep_minutes=line.menu_item.prep_minutes,
            ))

        breakup = self.price_breakup(items_subtotal, self.delivery_fee(restaurant))   # CHANGED (#48)

        # Rule 6: a new order starts as "pending" (it becomes "paid" after payment, Rule 11)
        order = Order(
            user_id=user_id,
            restaurant_id=restaurant.id,
            status="pending",
            items_subtotal=breakup.items_subtotal,
            service_fee=breakup.service_fee,
            delivery_fee=breakup.delivery_fee,
            surcharge=breakup.surcharge,
            total=breakup.total,
            # NEW Rule 21 (#48): keep the % and surcharge name this order was charged with
            service_fee_percent=breakup.service_fee_percent,
            surcharge_label=breakup.surcharge_label,
            delivery_address_line=details.address_line,
            delivery_city=details.city,
            delivery_postcode=details.postcode,
            phone=details.phone,
        )

        # Rule 8: ask Stripe to get ready for a payment of EXACTLY the order total.
        # The amount comes from OUR price breakup, never from the browser.
        # (Done before saving: if Stripe is down, no order is saved at all.)
        payment_id, client_secret = self.payment_client.create_payment(
            to_stripe_pennies(breakup.total), "SnackTrack order")
        payment = Payment(provider="stripe", provider_ref=payment_id,
                          amount=breakup.total, status="pending")

        # Rule 5: the order, ALL its lines and its payment row are saved in ONE transaction:
        # if anything fails, nothing is saved.
        # The cart is KEPT for now; it is emptied once payment succeeds (Rule 11).
        order = self.order_repo.create_with_items(order, items, payment)
        placed = self.to_order_out(order, restaurant.name)
        return PlacedOrderOut(**placed.model_dump(), client_secret=client_secret)

    # POST /api/orders/{id}/confirm-payment: called by the browser after Stripe's card box finishes
    def confirm_payment(self, user_id: int, order_id: int) -> OrderOut:
        # Rule 9: the order must exist AND belong to this customer
        order = self.order_repo.get_by_id(order_id)
        if order is None or order.user_id != user_id:
            raise OrderNotFoundError("Order not found")
        restaurant = self.restaurant_repo.get_by_id(order.restaurant_id)

        # Rule 10: already paid? Just send it back (pressing twice does no harm).
        # Any status after "pending" (paid, preparing, ...) means it was paid.
        if order.status != "pending":
            return self.to_order_out(order, restaurant.name)

        # Rule 11: NEVER trust the browser saying "I paid". Ask Stripe what really happened,
        # and check Stripe took the FULL order total.
        payment = order.payments[-1]                       # the latest payment for this order
        status, amount_pennies = self.payment_client.get_payment(payment.provider_ref)
        if status == "succeeded" and amount_pennies == to_stripe_pennies(order.total):
            # Paid: empty the cart AND mark the order paid in ONE transaction
            # (commit=False: the cart delete waits for mark_paid's commit)
            self.cart_repo.clear(user_id, commit=False)
            # Rule 13 (#54): start the countdown. Saved in the same commit as "paid".
            order.paid_at = self.utc_now()
            order.estimated_delivery_at = self.estimate_delivery(order, restaurant)
            # Saved now (with today's demo speed), so the step times never change afterwards
            speed = self.settings_repo.get().demo_speed or 1
            longest_prep = max(item.prep_minutes for item in order.items)
            order.ready_at = order.paid_at + timedelta(minutes=longest_prep / speed)
            order.pickup_at = order.ready_at + timedelta(minutes=PICKUP_MINUTES / speed)
            # Rule 18 (#54): the PROMISE = real arrival + 2 minute buffer, so we arrive early
            order.promised_at = (order.estimated_delivery_at
                                 + timedelta(minutes=BUFFER_MINUTES / speed))
            order = self.order_repo.mark_paid(order, payment)
            ORDERS_PAID.inc()                  # NEW (#105): business metric, after the commit
            # Rule 17 (#77): tell everyone else "this order is paid", AFTER the commit
            # (so a consumer never sees an order that isn't saved yet).
            # publish() never raises: if Kafka is down the payment still succeeds.
            if self.event_publisher is not None:
                self.event_publisher.publish(order_number(order.id),
                                             self.order_paid_event(order, restaurant))
            return self.to_order_out(order, restaurant.name)

        # Rule 12: not paid -> the payment is "failed", the order stays "pending"
        # and the cart is KEPT, so the customer can try again.
        self.order_repo.mark_payment_failed(payment)
        PAYMENTS_FAILED.inc()                  # NEW (#105): business metric
        raise PaymentFailedError("Payment failed, please try again")

    # Rule 17 (#77): the "order paid" event. Plain JSON (text and numbers only):
    # Decimal money becomes a string like "7.25" so no pennies are lost,
    # and times become ISO text like "2026-12-16T13:55:00+00:00".
    def order_paid_event(self, order, restaurant) -> dict:
        return {
            "event": "order_paid",
            "order_id": order.id,
            "order_number": order_number(order.id),
            "user_id": order.user_id,
            "restaurant_id": restaurant.id,
            "restaurant_name": restaurant.name,
            "total": str(order.total),
            "items": [{"name": item.name, "size": item.size_name, "quantity": item.quantity}
                      for item in order.items],
            "paid_at": order.paid_at.isoformat(),
            "ready_at": order.ready_at.isoformat(),
            "pickup_at": order.pickup_at.isoformat(),
            "estimated_delivery_at": order.estimated_delivery_at.isoformat(),
        }

    # The time right now in UTC (a test can fix "now"). The database saves times in UTC;
    # the browser shows them in the customer's own time zone.
    def utc_now(self) -> datetime:
        return (self.now or datetime.now(timezone.utc)).astimezone(timezone.utc)

    # Miles from the restaurant to a delivery postcode, or None if we can't tell
    # (no postcode client, postcodes.io down, or an unknown postcode)
    def miles_to(self, restaurant, postcode: str) -> float | None:
        if self.postcode_client is None:
            return None
        try:
            lat, lng, _ = self.postcode_client.lookup(postcode.replace(" ", ""))
        except Exception:
            return None                    # don't stop the order because postcodes.io is down
        return miles_between(restaurant.latitude, restaurant.longitude, lat, lng)

    # Rule 13 (#54): arrival time = paid time + (longest prep + 5 min pickup + travel) / demo speed.
    # Travel comes from the distance between the restaurant and the delivery postcode.
    def estimate_delivery(self, order, restaurant) -> datetime:
        miles = self.miles_to(restaurant, order.delivery_postcode)   # None -> standard travel time
        order.delivery_miles = miles      # NEW (#54): kept for the "How we worked it out" box
        minutes = delivery_minutes([item.prep_minutes for item in order.items], miles)
        speed = self.settings_repo.get().demo_speed or 1     # 1 = real time
        return order.paid_at + timedelta(minutes=minutes / speed)

    # NEW (#54): the "How we worked it out" box. Same recipe as Rule 13, step by step:
    # longest prep (the kitchen makes dishes at the same time) + pickup + ride.
    # None until the order is paid.
    def delivery_working(self, order) -> DeliveryWorking | None:
        if order.paid_at is None:
            return None
        slowest = max(order.items, key=lambda item: item.prep_minutes)
        ride = travel_minutes(order.delivery_miles)
        return DeliveryWorking(
            longest_prep_dish=slowest.name,
            longest_prep_minutes=slowest.prep_minutes,
            pickup_minutes=PICKUP_MINUTES,
            ride_miles=round(order.delivery_miles, 1) if order.delivery_miles is not None else None,
            ride_minutes=ride,
            total_minutes=slowest.prep_minutes + PICKUP_MINUTES + ride,
            buffer_minutes=BUFFER_MINUTES,
            promise_minutes=slowest.prep_minutes + PICKUP_MINUTES + ride + BUFFER_MINUTES,
        )

    # GET /api/orders (#33): my orders, newest first (Rule 14)
    def list_orders(self, user_id: int) -> list[OrderSummary]:
        orders = self.order_repo.list_for_user(user_id)
        return [OrderSummary(
                    id=order.id,
                    order_number=order_number(order.id),
                    restaurant_name=order.restaurant.name,
                    created_at=order.created_at,
                    total=float(order.total),
                    status=order.status,
                    payment_status=order.payments[-1].status if order.payments else None,
                    estimated_delivery_at=order.estimated_delivery_at,
                    # NEW (#54): orders paid before the buffer existed have no promise:
                    # use the estimate instead ("or")
                    promised_at=order.promised_at or order.estimated_delivery_at,
                    # NEW (#38): my stars if I rated it, None if not rated yet
                    my_stars=order.rating.stars if order.rating is not None else None,
                )
                for order in orders]

    # GET /api/orders/{id} (#33, #54): one of MY orders, with the countdown times
    def get_order(self, user_id: int, order_id: int) -> OrderOut:
        # Rule 15: someone else's order (or no such order) -> 404, same as Rule 9
        order = self.order_repo.get_by_id(order_id)
        if order is None or order.user_id != user_id:
            raise OrderNotFoundError("Order not found")
        return self.to_order_out(order, order.restaurant.name)

    # Turns an Order row into the OrderOut shape the browser gets
    def to_order_out(self, order, restaurant_name: str) -> OrderOut:
        # CHANGED (#48): the order's OWN % and surcharge name (Rule 21). Orders from before #48
        # have none saved (None), so they show the current settings like before.
        settings = self.settings_repo.get()
        percent = getattr(order, "service_fee_percent", None)
        if percent is None:
            percent = settings.service_fee_percent
        label = getattr(order, "surcharge_label", None) or settings.surcharge_label
        return OrderOut(
            id=order.id,
            order_number=order_number(order.id),
            status=order.status,
            restaurant_id=order.restaurant_id,
            restaurant_name=restaurant_name,
            items=[OrderItemOut(name=i.name, size_name=i.size_name, unit_price=float(i.unit_price),
                                quantity=i.quantity, line_total=float(i.line_total),
                                prep_minutes=i.prep_minutes)
                   for i in order.items],
            breakup=PriceBreakup(
                items_subtotal=float(order.items_subtotal),
                service_fee_percent=float(percent),
                service_fee=float(order.service_fee),
                delivery_fee=float(order.delivery_fee),
                surcharge=float(order.surcharge),
                surcharge_label=label if float(order.surcharge) > 0 else None,
                total=float(order.total),
            ),
            delivery_address_line=order.delivery_address_line,
            delivery_city=order.delivery_city,
            delivery_postcode=order.delivery_postcode,
            phone=order.phone,
            created_at=order.created_at,
            # NEW (#54): the countdown. server_time lets the browser correct a wrong laptop clock.
            payment_status=order.payments[-1].status if order.payments else None,
            paid_at=order.paid_at,
            ready_at=order.ready_at,
            pickup_at=order.pickup_at,
            estimated_delivery_at=order.estimated_delivery_at,
            promised_at=order.promised_at or order.estimated_delivery_at,    # NEW (#54)
            working=self.delivery_working(order),
            server_time=self.utc_now(),
            # NEW (#34): the same Rule 2 the cancel itself uses, so the button and the
            # backend always agree
            can_cancel=can_cancel(order, self.utc_now()),
            cancel_until=cancel_until(order),
            cancelled_at=order.cancelled_at,
        )
