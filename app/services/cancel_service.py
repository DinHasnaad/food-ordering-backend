# cancel_service.py (#34)
# The RULES for cancelling an order and giving the money back (Stripe TEST mode refund).
#
# Rule 1: the order must exist and be MINE (someone else's order -> 404, we don't say which)
# Rule 2: a cancel is allowed in TWO cases only:
#         a) within 2 minutes of paying, while the order is Paid or Preparing, and
#            before the rider collects it (whichever ends first, see cancel_until)
#            (the status mover starts Preparing straight away, so "Paid" alone lasts
#            under a second: the 2 minutes are the customer's grace period), or
#         b) the order is more than 15 minutes past the time we promised and still
#            not delivered (something went wrong, so the customer can walk away)
# Rule 3: anything else is refused (400): not paid yet, out for delivery inside the
#         promise, delivered, or already cancelled. The page hides the button too.
# Rule 4: the FULL amount goes back through Stripe FIRST. If Stripe can't be reached,
#         nothing is saved (503) and the customer can try again.
#         The idempotency key "refund-order-<id>" means a retry can never refund twice.
# Rule 5: the order becomes "cancelled" and its payment "refunded" in ONE commit
# Rule 6: AFTER the commit, an "order_cancelled" event goes to Kafka, so the bell gets a
#         message and the open order page updates live (the status mover ignores
#         cancelled orders, because it only moves Paid, Preparing and Out for delivery)

from datetime import datetime, timedelta, timezone

from app.models.order import order_number
from app.schemas.order import CancelOut

CANCEL_WINDOW_MINUTES = 2      # Rule 2a: the grace period after paying
LATE_CANCEL_MINUTES = 15       # Rule 2b: how late an order must be before it can be cancelled


class OrderNotFoundError(Exception):       # 404
    pass


class CannotCancelError(Exception):        # 400
    pass


# Rule 2a: when the 2-minute window ends (None if the order isn't paid yet).
# It also ends when the rider collects the food (pickup_at), whichever comes FIRST.
# In real time pickup is always later than 2 minutes, but with a demo speed (e.g. 10x)
# the whole journey can take about 2 minutes, and food that has left the restaurant
# must not be cancellable.
def cancel_until(order) -> datetime | None:
    if order.paid_at is None:
        return None
    window_end = order.paid_at + timedelta(minutes=CANCEL_WINDOW_MINUTES)
    if order.pickup_at is not None:
        return min(window_end, order.pickup_at)
    return window_end


# Rule 2: can this order be cancelled at this moment? Used by the cancel itself AND by
# GET /api/orders/{id} (can_cancel), so the button and the backend always agree.
def can_cancel(order, now: datetime) -> bool:
    # Rule 2a: inside the 2-minute window, before the rider has the food
    window_end = cancel_until(order)
    if order.status in ("paid", "preparing") and window_end is not None and now <= window_end:
        return True
    # Rule 2b: paid, still not delivered, and more than 15 minutes past the promise
    promise = order.promised_at or order.estimated_delivery_at
    if (order.status in ("paid", "preparing", "out_for_delivery") and promise is not None
            and now > promise + timedelta(minutes=LATE_CANCEL_MINUTES)):
        return True
    return False


class CancelService:
    # The repository, the Stripe client and the Kafka publisher are passed in,
    # so a test can pass fakes instead. "now" can be fixed by a test.
    def __init__(self, order_repo, payment_client, event_publisher=None,
                 now: datetime | None = None):
        self.order_repo = order_repo
        self.payment_client = payment_client
        self.event_publisher = event_publisher
        self.now = now

    def utc_now(self) -> datetime:
        return self.now or datetime.now(timezone.utc)

    # POST /api/orders/{id}/cancel
    def cancel_order(self, user_id: int, order_id: int) -> CancelOut:
        # Rule 1: only my own order
        order = self.order_repo.get_by_id(order_id)
        if order is None or order.user_id != user_id:
            raise OrderNotFoundError("Order not found")

        # Rules 2 and 3: is a cancel allowed right now?
        now = self.utc_now()
        if order.status == "cancelled":
            raise CannotCancelError("This order is already cancelled")
        if not can_cancel(order, now):
            raise CannotCancelError("This order can no longer be cancelled")

        # Rule 4: refund the FULL amount through Stripe first.
        # If this raises PaymentServiceError, nothing below runs and nothing is saved.
        payment = order.payments[-1]                  # the payment that succeeded
        refund_id, _ = self.payment_client.refund_payment(
            payment.provider_ref, idempotency_key=f"refund-order-{order.id}")

        # Rule 5: cancelled + refunded, saved together
        order = self.order_repo.mark_cancelled(order, payment, refund_id, now)

        # Rule 6: tell everyone else, AFTER the commit (publish never raises)
        if self.event_publisher is not None:
            self.event_publisher.publish(order_number(order.id), {
                "event": "order_cancelled",
                "order_id": order.id,
                "order_number": order_number(order.id),
                "user_id": order.user_id,
                "restaurant_name": order.restaurant.name,
                "status": "cancelled",
                "refunded_amount": str(order.total),
                "at": now.isoformat(),
            })

        return CancelOut(order_id=order.id, order_number=order_number(order.id),
                         status=order.status, payment_status=payment.status,
                         refunded_amount=float(order.total), cancelled_at=order.cancelled_at)
