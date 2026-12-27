# order_status_service.py (#32)
# The business rules for moving an order along: Paid -> Preparing -> Out for delivery -> Delivered.
# The status mover consumer (consumers/status_mover.py) calls this; in the demo it plays
# the restaurant and the rider. Every change is saved in PostgreSQL FIRST, then sent to
# Kafka as a new event, so the notification consumer (and anyone else) hears about it.
#
# Rule 1: only an "order_paid" event starts an order moving (other events are ignored here)
# Rule 2: the order must exist and still be "paid"; anything else is ignored, so reading
#         the same event twice does no harm, and a pending (unpaid) order never moves
# Rule 3: Preparing starts straight away when the order is paid
# Rule 4: Out for delivery once pickup_at has passed (saved at payment, #54)
# Rule 5: Delivered once estimated_delivery_at has passed
# Rule 6: every change is saved, THEN sent as an event (order_preparing, order_out_for_delivery,
#         order_delivered) keyed by the order number

from datetime import datetime, timezone

from app.models.order import order_number
from app.telemetry import tracer                         # NEW (step 48)

# What comes after each status (Rules 4 and 5)
NEXT_STATUS = {"preparing": "out_for_delivery", "out_for_delivery": "delivered"}


class OrderStatusService:
    # order_repo reads and saves orders; event_publisher sends events to Kafka.
    # "now" can be fixed by a test; normally None = the real time.
    def __init__(self, order_repo, event_publisher, now: datetime | None = None):
        self.order_repo = order_repo
        self.event_publisher = event_publisher
        self.now = now

    def utc_now(self) -> datetime:
        return self.now or datetime.now(timezone.utc)

    # Called for EVERY event the status mover reads from Kafka
    def handle_event(self, event: dict):
        # Rule 1: only "order_paid" starts the journey
        if event.get("event") != "order_paid":
            return
        # Rule 2: the order must exist and still be "paid" (not already moved, not unpaid)
        order = self.order_repo.get_by_id(event["order_id"])
        if order is None or order.status != "paid":
            return
        # Rule 3: the restaurant starts preparing straight away
        self.change_status(order, "preparing")

    # Called about once a second by the status mover: moves every order whose time has come
    def move_due_orders(self) -> int:
        moved = 0
        # Rules 4 and 5: the repository finds the orders whose pickup / delivery time has passed
        for order in self.order_repo.list_due_to_move(self.utc_now()):
            # NEW (#105 step 48): a timed move is not started by a request or an event, so it
            # starts its OWN trace, e.g. "move ST-10004 to out_for_delivery". The consumers
            # that read the event it publishes join this trace, and the log lines get its ID.
            with tracer.start_as_current_span(
                    f"move {order_number(order.id)} to {NEXT_STATUS[order.status]}",
                    attributes={"order.number": order_number(order.id)}):
                self.change_status(order, NEXT_STATUS[order.status])
            moved += 1
        return moved

    # Rule 6: save first, then tell everyone (publish never raises, see event_publisher.py)
    def change_status(self, order, status: str):
        order = self.order_repo.set_status(order, status)
        self.event_publisher.publish(order_number(order.id), self.status_event(order))

    # The event sent after a change, e.g. {"event": "order_preparing", "status": "preparing", ...}
    # It carries the user and restaurant name so the notification consumer can write a
    # message without looking anything up.
    def status_event(self, order) -> dict:
        return {
            "event": f"order_{order.status}",
            "order_id": order.id,
            "order_number": order_number(order.id),
            "user_id": order.user_id,
            "restaurant_name": order.restaurant.name,
            "status": order.status,
            "at": self.utc_now().isoformat(),
        }
