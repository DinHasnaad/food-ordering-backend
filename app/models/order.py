# order.py (model)
# The orders and order_items tables (#41).
# An order is a COPY of the cart at the moment the customer pays:
# names, sizes and prices are copied in, so the order keeps the price it was
# charged even if the restaurant changes its menu later.

from sqlalchemy import Column, DateTime, Float, ForeignKey, Integer, Numeric, String, func
from sqlalchemy.dialects.postgresql import JSONB          # NEW (#128)
from sqlalchemy.orm import relationship

from app.database import Base


class Order(Base):
    __tablename__ = "orders"

    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    restaurant_id = Column(Integer, ForeignKey("restaurants.id"), nullable=False)
    # "pending" -> "paid" -> "preparing" -> "out_for_delivery" -> "delivered"
    # or "cancelled" (NEW, #34: the customer cancelled and got a full refund)
    status = Column(String(20), nullable=False, server_default="pending")

    # The price breakup, saved so the order keeps what it was charged (Numeric = exact money)
    items_subtotal = Column(Numeric(8, 2), nullable=False)
    service_fee = Column(Numeric(8, 2), nullable=False)      # platform markup
    delivery_fee = Column(Numeric(8, 2), nullable=False)
    surcharge = Column(Numeric(8, 2), nullable=False)        # e.g. rain; 0 when switched off
    total = Column(Numeric(8, 2), nullable=False)
    # NEW (#48): the service fee % and surcharge name used for THIS order, so an old order
    # still shows "Service fee (5%)" after the admin changes it to 8%.
    # Empty (NULL) for orders placed before #48: those show the current settings instead.
    service_fee_percent = Column(Numeric(4, 2), nullable=True)
    surcharge_label = Column(String(50), nullable=True)

    # Where to deliver (copied from the checkout form)
    delivery_address_line = Column(String(200), nullable=False)
    delivery_city = Column(String(100), nullable=True)
    delivery_postcode = Column(String(8), nullable=False)
    phone = Column(String(11), nullable=False)

    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    # The live countdown (#54). Both stay empty until the payment succeeds.
    paid_at = Column(DateTime(timezone=True), nullable=True)
    estimated_delivery_at = Column(DateTime(timezone=True), nullable=True)
    # NEW (#54, #32): when the food should be ready and when the rider collects it.
    # Saved at payment (with that moment's demo speed), so the steps never change afterwards.
    # The Kafka status mover (consumers/status_mover.py) uses them to move the order on.
    ready_at = Column(DateTime(timezone=True), nullable=True)
    pickup_at = Column(DateTime(timezone=True), nullable=True)
    # NEW (#54): miles from the restaurant to the delivery postcode, saved at payment for
    # the "How we worked it out" box. Empty if the postcode couldn't be looked up.
    delivery_miles = Column(Float, nullable=True)
    # NEW (#54): the time PROMISED to the customer = estimated_delivery_at + a 2 minute buffer.
    # The countdown counts down to this; the rider (status mover) still arrives at
    # estimated_delivery_at, so the order lands about 2 minutes early.
    promised_at = Column(DateTime(timezone=True), nullable=True)
    # NEW (#34): when the customer cancelled the order. Empty = not cancelled.
    cancelled_at = Column(DateTime(timezone=True), nullable=True)
    # NEW (#128 live rider map): planned ONCE by the status mover when the order is paid.
    # All empty until then (and for orders from before #128, which simply show no map).
    delivery_lat = Column(Float, nullable=True)          # the customer's point on the map
    delivery_lng = Column(Float, nullable=True)
    # The route as a list of [lat, lng] points along the streets. JSONB = PostgreSQL keeps
    # it as JSON (one list per order, always read and written whole, never searched)
    route_points = Column(JSONB, nullable=True)
    route_source = Column(String(10), nullable=True)     # "road" or "straight" (fallback)
    route_miles = Column(Float, nullable=True)

    # order.restaurant = the restaurant row (many orders -> one restaurant) (NEW, #33)
    restaurant = relationship("Restaurant")

    # order.items = the order's lines (one-to-many)
    items = relationship("OrderItem", order_by="OrderItem.id")
    # order.payments = the Stripe payments for this order (one-to-many) (NEW, #41 part 2)
    payments = relationship("Payment", order_by="Payment.id")
    # NEW (#38): this order's rating (None until the customer rates it).
    # uselist=False: one rating per order, so order.rating is ONE row, not a list.
    rating = relationship("Rating", uselist=False)


class OrderItem(Base):
    __tablename__ = "order_items"

    id = Column(Integer, primary_key=True)
    # ondelete="CASCADE": deleting an order deletes its lines too
    order_id = Column(Integer, ForeignKey("orders.id", ondelete="CASCADE"),
                      nullable=False, index=True)
    menu_item_id = Column(Integer, ForeignKey("menu_items.id"), nullable=False)
    # COPIES at the time of ordering (see the note at the top)
    name = Column(String(100), nullable=False)          # e.g. "Chicken Shawarma Wrap"
    size_name = Column(String(20), nullable=True)       # e.g. "Large"; empty for one-size dishes
    unit_price = Column(Numeric(6, 2), nullable=False)
    quantity = Column(Integer, nullable=False)
    line_total = Column(Numeric(8, 2), nullable=False)
    prep_minutes = Column(Integer, nullable=False)      # the countdown (#54) will use this


# Order numbers shown to customers look like "ST-10482": 10000 + the order's id
def order_number(order_id: int) -> str:
    return f"ST-{10000 + order_id}"


# NEW (#35): the other way round, "ST-10012" -> 12 (the bell links to /orders/12)
def order_id_from_number(number: str) -> int:
    return int(number.removeprefix("ST-")) - 10000
