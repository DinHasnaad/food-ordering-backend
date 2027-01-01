# test_cancel.py (#34)
# Checks the cancel and refund rules (app/services/cancel_service.py) with a fake
# order repository, a fake Stripe client and a fake Kafka publisher (no database,
# no internet, no Stripe key needed).

from datetime import datetime, timedelta, timezone
from decimal import Decimal
from types import SimpleNamespace

import pytest

from app.payment_client import PaymentServiceError
from app.services.cancel_service import (CancelService, CannotCancelError,
                                         OrderNotFoundError, can_cancel)

PAID_AT = datetime(2026, 12, 19, 12, 0, tzinfo=timezone.utc)
PROMISED_AT = PAID_AT + timedelta(minutes=25)      # the time shown to the customer


# One paid order (id 19) for customer 4, built fresh for each test
def make_order(status="preparing", user_id=4):
    payment = SimpleNamespace(provider_ref="pi_test_19", status="succeeded", refund_ref=None)
    return SimpleNamespace(id=19, user_id=user_id, status=status, total=Decimal("13.02"),
                           paid_at=PAID_AT, promised_at=PROMISED_AT,
                           pickup_at=PAID_AT + timedelta(minutes=15),
                           estimated_delivery_at=PROMISED_AT - timedelta(minutes=2),
                           cancelled_at=None, payments=[payment],
                           restaurant=SimpleNamespace(name="Alya's Grill"))


class FakeOrderRepository:
    def __init__(self, order):
        self.order = order

    def get_by_id(self, order_id):
        return self.order if order_id == self.order.id else None

    # same as the real one: cancelled + refunded together
    def mark_cancelled(self, order, payment, refund_ref, cancelled_at):
        order.status = "cancelled"
        order.cancelled_at = cancelled_at
        payment.status = "refunded"
        payment.refund_ref = refund_ref
        return order


# Fake Stripe: remembers every refund asked for; can pretend Stripe is down
class FakePaymentClient:
    def __init__(self, down=False):
        self.down = down
        self.refunds = []

    def refund_payment(self, payment_id, idempotency_key):
        if self.down:
            raise PaymentServiceError("Refund service is not available. Please try again later.")
        self.refunds.append((payment_id, idempotency_key))
        return "re_test_1", "succeeded"


class FakePublisher:
    def __init__(self):
        self.events = []

    def publish(self, key, event):
        self.events.append((key, event))


def make_service(order, minutes_after_paying, stripe_down=False):
    return CancelService(FakeOrderRepository(order), FakePaymentClient(down=stripe_down),
                         FakePublisher(), now=PAID_AT + timedelta(minutes=minutes_after_paying))


# Rules 2a, 4, 5, 6: inside the 2-minute window -> cancelled, FULL refund, event sent
def test_cancel_within_two_minutes_refunds_in_full():
    order = make_order("preparing")
    service = make_service(order, 1)
    result = service.cancel_order(4, 19)
    assert result.status == "cancelled"
    assert result.payment_status == "refunded"
    assert result.refunded_amount == 13.02
    assert order.payments[0].refund_ref == "re_test_1"
    # Rule 4: the idempotency key means a retry can never refund twice
    assert service.payment_client.refunds == [("pi_test_19", "refund-order-19")]
    # Rule 6: the event for the bell and the live page
    key, event = service.event_publisher.events[0]
    assert key == "ST-10019"
    assert event["event"] == "order_cancelled"


# Rule 3: after the 2-minute window (and not late) -> refused, nothing refunded
def test_cancel_after_two_minutes_is_refused():
    order = make_order("preparing")
    service = make_service(order, 3)
    with pytest.raises(CannotCancelError):
        service.cancel_order(4, 19)
    assert order.status == "preparing"
    assert service.payment_client.refunds == []


# Rule 2b: more than 15 minutes past the promised time and not delivered -> allowed
def test_cancel_when_very_late_is_allowed():
    order = make_order("out_for_delivery")
    late = 25 + 16                      # promised at +25 min, now 16 minutes after that
    assert make_service(order, late).cancel_order(4, 19).status == "cancelled"


# Rule 2b: late but only by 10 minutes -> still refused
def test_cancel_when_only_a_little_late_is_refused():
    with pytest.raises(CannotCancelError):
        make_service(make_order("out_for_delivery"), 25 + 10).cancel_order(4, 19)


# Rule 3: a delivered order can't be cancelled, even when it arrived very late
def test_delivered_order_cannot_be_cancelled():
    with pytest.raises(CannotCancelError):
        make_service(make_order("delivered"), 60).cancel_order(4, 19)


# Rule 3: cancelling twice -> the second one is refused, and only ONE refund was asked for
def test_cancel_twice_is_refused():
    order = make_order("paid")
    service = make_service(order, 0)
    service.cancel_order(4, 19)
    with pytest.raises(CannotCancelError):
        service.cancel_order(4, 19)
    assert len(service.payment_client.refunds) == 1


# Rule 1: someone else's order -> 404 (we don't say it exists)
def test_cannot_cancel_someone_elses_order():
    with pytest.raises(OrderNotFoundError):
        make_service(make_order(user_id=9), 1).cancel_order(4, 19)


# Rule 4: Stripe down -> error, and the order is NOT cancelled (nothing saved, no event)
def test_stripe_down_changes_nothing():
    order = make_order("preparing")
    service = make_service(order, 1, stripe_down=True)
    with pytest.raises(PaymentServiceError):
        service.cancel_order(4, 19)
    assert order.status == "preparing"
    assert order.payments[0].status == "succeeded"
    assert service.event_publisher.events == []


# Rule 2a: demo speed 10x -> the rider collects after 1 minute, so the window ends THEN,
# not at 2 minutes (food that has left the restaurant can't be cancelled)
def test_window_ends_early_when_rider_collects_first():
    order = make_order("preparing")
    order.pickup_at = PAID_AT + timedelta(minutes=1)
    assert can_cancel(order, PAID_AT + timedelta(seconds=50)) is True
    assert can_cancel(order, PAID_AT + timedelta(seconds=70)) is False


# Rule 2: the button rule on its own (GET /api/orders/{id} sends it as can_cancel)
def test_can_cancel_for_the_button():
    assert can_cancel(make_order("paid"), PAID_AT + timedelta(seconds=30)) is True
    assert can_cancel(make_order("pending"), PAID_AT) is False          # not paid yet
    assert can_cancel(make_order("cancelled"), PAID_AT) is False


# Rule 6: cancelling sends an order_cancelled event with everything the notification
# microservice needs for its bell message (CHANGED #136: the bell message itself is now
# tested in notification-service/tests/test_bell_rules.py)
def test_cancelled_event_has_what_the_bell_needs():
    order = make_order("preparing")
    service = make_service(order, 1)
    service.cancel_order(4, 19)
    _, event = service.event_publisher.events[0]
    assert event["event"] == "order_cancelled"
    assert event["status"] == "cancelled"
    assert event["order_number"] == "ST-10019"
    assert event["user_id"] == 4
    assert "restaurant_name" in event and "at" in event
