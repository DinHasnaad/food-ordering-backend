# test_order_status.py (#32, #77)
# Checks the status mover's rules (app/services/order_status_service.py) and the
# consumers' retry + dead-letter rule (consumers/runner.py). No database, no Kafka:
# fake repository and fake publisher.

from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

from consumers.runner import handle_with_retry
from app.event_publisher import DEAD_LETTER_TOPIC
from app.services.order_status_service import OrderStatusService

PAID_AT = datetime(2026, 12, 14, 12, 0, tzinfo=timezone.utc)


# A fake order with the times saved at payment: ready +7, pickup +12, delivered +22 minutes
def make_order(status="paid"):
    return SimpleNamespace(id=10, user_id=1, status=status,
                           restaurant=SimpleNamespace(name="Wrap Rapid"),
                           pickup_at=PAID_AT + timedelta(minutes=12),
                           estimated_delivery_at=PAID_AT + timedelta(minutes=22))


# Fake repository: one order kept in memory; list_due_to_move uses the same rule as the real SQL
class FakeOrderRepository:
    def __init__(self, order):
        self.order = order

    def get_by_id(self, order_id):
        return self.order if order_id == self.order.id else None

    def set_status(self, order, status):
        order.status = status
        return order

    def list_due_to_move(self, now):
        order = self.order
        if order.status == "preparing" and order.pickup_at <= now:
            return [order]
        if order.status == "out_for_delivery" and order.estimated_delivery_at <= now:
            return [order]
        return []


# Fake publisher: remembers what would have been sent to Kafka
class FakePublisher:
    def __init__(self):
        self.sent = []      # list of (topic, key, event)

    def publish(self, key, event, topic="food-orders"):
        self.sent.append((topic, key, event))
        return True


def make_service(order, minutes_after_paying=0):
    now = PAID_AT + timedelta(minutes=minutes_after_paying)
    return OrderStatusService(FakeOrderRepository(order), FakePublisher(), now=now)


PAID_EVENT = {"event": "order_paid", "order_id": 10, "order_number": "ST-10010"}


# Rules 1, 3 and 6: order_paid -> Preparing, and an order_preparing event is sent
def test_paid_event_starts_preparing():
    order = make_order()
    service = make_service(order)
    service.handle_event(PAID_EVENT)
    assert order.status == "preparing"
    topic, key, event = service.event_publisher.sent[0]
    assert key == "ST-10010"
    assert event["event"] == "order_preparing"
    assert event["restaurant_name"] == "Wrap Rapid"


# Rule 2: the same event read twice changes nothing the second time (no second event)
def test_same_event_twice_is_harmless():
    order = make_order()
    service = make_service(order)
    service.handle_event(PAID_EVENT)
    service.handle_event(PAID_EVENT)
    assert len(service.event_publisher.sent) == 1


# Rule 2: an order that was never paid (failed payment) never moves
def test_unpaid_order_never_moves():
    order = make_order(status="pending")
    service = make_service(order, minutes_after_paying=60)
    service.handle_event(PAID_EVENT)
    service.move_due_orders()
    assert order.status == "pending"
    assert service.event_publisher.sent == []


# Rule 1: other events (e.g. our own order_preparing) are ignored by handle_event
def test_other_events_are_ignored():
    order = make_order()
    service = make_service(order)
    service.handle_event({"event": "order_preparing", "order_id": 10})
    assert order.status == "paid"


# Rule 4: before pickup_at it stays Preparing; after it, Out for delivery
def test_out_for_delivery_after_pickup_time():
    order = make_order(status="preparing")
    assert make_service(order, minutes_after_paying=11).move_due_orders() == 0
    assert order.status == "preparing"
    assert make_service(order, minutes_after_paying=12).move_due_orders() == 1
    assert order.status == "out_for_delivery"


# Rule 5: Delivered once the estimated delivery time has passed, with an order_delivered event
def test_delivered_after_estimated_time():
    order = make_order(status="out_for_delivery")
    service = make_service(order, minutes_after_paying=22)
    service.move_due_orders()
    assert order.status == "delivered"
    assert service.event_publisher.sent[0][2]["event"] == "order_delivered"


# Runner: a handler that fails twice then works -> handled, nothing on the dead-letter topic
def test_retry_then_success():
    calls = []

    def flaky(event):
        calls.append(1)
        if len(calls) < 3:
            raise RuntimeError("database busy")

    publisher = FakePublisher()
    assert handle_with_retry(PAID_EVENT, flaky, publisher, "test-group", wait_seconds=0) is True
    assert len(calls) == 3
    assert publisher.sent == []


# Runner: fails all 3 times -> ONE copy on the dead-letter topic, with the error and the group
def test_three_failures_go_to_dead_letter():
    def broken(event):
        raise RuntimeError("bad event")

    publisher = FakePublisher()
    assert handle_with_retry(PAID_EVENT, broken, publisher, "test-group", wait_seconds=0) is False
    topic, key, event = publisher.sent[0]
    assert topic == DEAD_LETTER_TOPIC
    assert key == "ST-10010"
    assert event["error"] == "bad event"
    assert event["failed_in"] == "test-group"
