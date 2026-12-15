# checkout_service.py
# The RULES for checkout (#41): the price breakup and placing an order.
# It never touches the database directly; it asks the repositories.
# Payment (Stripe test mode) comes in part 2: for now an order is saved as "pending".

from datetime import datetime
from decimal import ROUND_HALF_UP, Decimal

from app.models.order import Order, OrderItem, order_number
from app.opening_hours import open_status, uk_now
from app.schemas.order import CheckoutQuote, DeliveryDetails, OrderItemOut, OrderOut, PriceBreakup
from app.services.cart_service import CartService

PENNY = Decimal("0.01")


# Rounds to whole pennies, halves going up: 0.805 -> 0.81
def to_pennies(amount: Decimal) -> Decimal:
    return amount.quantize(PENNY, rounding=ROUND_HALF_UP)


# 400: checkout can't go ahead (empty cart, restaurant closed, dish sold out)
class CheckoutError(Exception):
    pass


class CheckoutService:
    # All the repositories are passed in, so a test can pass fakes instead.
    # "now" can be given by a test; normally None = UK time right now.
    def __init__(self, cart_repo, restaurant_repo, order_repo, settings_repo, user_repo,
                 now: datetime | None = None):
        self.cart_repo = cart_repo
        self.restaurant_repo = restaurant_repo
        self.order_repo = order_repo
        self.settings_repo = settings_repo
        self.user_repo = user_repo
        self.now = now
        # Reuse the cart rules to build the cart with live prices (no copy of that code here)
        self.cart_service = CartService(cart_repo, restaurant_repo, now)

    # Rule 4: the price breakup. Fees come from platform_settings, not hard-coded.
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
            if not line.menu_item.is_available:
                raise CheckoutError(f"Sorry, {line.menu_item.name} is sold out. Please remove it from your cart.")
        return lines, restaurant

    # GET /api/checkout: the cart, the price breakup and the profile's address and phone
    def get_quote(self, user_id: int) -> CheckoutQuote:
        lines, restaurant = self.check_cart(user_id)
        cart = self.cart_service.get_cart(user_id)
        breakup = self.price_breakup(Decimal(str(cart.total)), Decimal(str(restaurant.delivery_fee)))
        user = self.user_repo.get_by_id(user_id)
        return CheckoutQuote(cart=cart, breakup=breakup,
                             address_line=user.address_line, city=user.city,
                             postcode=user.postcode, phone=user.phone)

    # POST /api/orders: turn the cart into an order
    def place_order(self, user_id: int, details: DeliveryDetails) -> OrderOut:
        lines, restaurant = self.check_cart(user_id)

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

        breakup = self.price_breakup(items_subtotal, Decimal(str(restaurant.delivery_fee)))

        # Rule 6: a new order starts as "pending" (it becomes "paid" after payment, part 2)
        order = Order(
            user_id=user_id,
            restaurant_id=restaurant.id,
            status="pending",
            items_subtotal=breakup.items_subtotal,
            service_fee=breakup.service_fee,
            delivery_fee=breakup.delivery_fee,
            surcharge=breakup.surcharge,
            total=breakup.total,
            delivery_address_line=details.address_line,
            delivery_city=details.city,
            delivery_postcode=details.postcode,
            phone=details.phone,
        )

        # Rule 5: the order and ALL its lines are saved in ONE transaction:
        # if anything fails, nothing is saved.
        # The cart is KEPT for now; it is emptied once payment succeeds (part 2).
        order = self.order_repo.create_with_items(order, items)
        return self.to_order_out(order, restaurant.name)

    # Turns an Order row into the OrderOut shape the browser gets
    def to_order_out(self, order, restaurant_name: str) -> OrderOut:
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
                service_fee_percent=float(self.settings_repo.get().service_fee_percent),
                service_fee=float(order.service_fee),
                delivery_fee=float(order.delivery_fee),
                surcharge=float(order.surcharge),
                surcharge_label=self.settings_repo.get().surcharge_label if float(order.surcharge) > 0 else None,
                total=float(order.total),
            ),
            delivery_address_line=order.delivery_address_line,
            delivery_city=order.delivery_city,
            delivery_postcode=order.delivery_postcode,
            phone=order.phone,
            created_at=order.created_at,
        )
