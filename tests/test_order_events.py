# test_order_events.py (#77)
# Checks Rule 17: a paid order sends ONE "order_paid" event, a failed payment sends none,
# and Kafka being down never stops a payment.
# Uses the same fakes and helpers as test_checkout.py (no database, no Stripe, no Kafka).

import pytest

from app.event_publisher import KafkaEventPublisher
from app.schemas.cart import CartAdd
from app.services.checkout_service import PaymentFailedError
from tests.test_checkout import DETAILS, make_service, place_and_pay


# A fake publisher: instead of sending to Kafka it just remembers what it was given.
# working=False pretends Kafka is down (the real publisher then returns False).
class FakeEventPublisher:
    def __init__(self, working=True):
        self.working = working
        self.sent = []          # list of (key, event)

    def publish(self, key, event):
        if self.working:
            self.sent.append((key, event))
        return self.working


# Helper: the usual test service, with a fake publisher plugged in
def make_service_with_events(working=True):
    service, cart = make_service()
    service.event_publisher = FakeEventPublisher(working)
    return service, cart


# Rule 17: paying sends ONE order_paid event, keyed by the order number, with the details
def test_paid_order_sends_order_paid_event():
    service, cart = make_service_with_events()
    order = place_and_pay(service, cart)
    assert len(service.event_publisher.sent) == 1
    key, event = service.event_publisher.sent[0]
    assert key == order.order_number                    # same order -> same partition, in order
    assert event["event"] == "order_paid"
    assert event["order_number"] == order.order_number
    assert event["total"] == str(service.order_repo.orders[0].total)   # money as text, no pennies lost
    assert event["items"][0]["quantity"] == 1
    assert event["ready_at"] == order.ready_at.isoformat()


# Rule 12 + 17: a declined card sends NO event (nothing should start cooking)
def test_failed_payment_sends_no_event():
    service, cart = make_service_with_events()
    cart.add_item(1, CartAdd(menu_item_id=1))
    placed = service.place_order(1, DETAILS)
    service.payment_client.status = "requires_payment_method"      # Stripe: card declined
    with pytest.raises(PaymentFailedError):
        service.confirm_payment(1, placed.id)
    assert service.event_publisher.sent == []


# Rule 10 + 17: pressing "confirm" twice sends the event only ONCE
def test_confirm_twice_sends_one_event():
    service, cart = make_service_with_events()
    order = place_and_pay(service, cart)
    service.confirm_payment(1, order.id)                           # second press
    assert len(service.event_publisher.sent) == 1


# Rule 17: Kafka down -> the payment STILL succeeds (the money is already taken)
def test_kafka_down_payment_still_succeeds():
    service, cart = make_service_with_events(working=False)
    order = place_and_pay(service, cart)
    assert order.status == "paid"


# The REAL publisher with nothing listening on that port: it gives up within a few seconds
# and returns False instead of raising an error (so checkout can never crash because of Kafka)
def test_real_publisher_returns_false_when_kafka_is_unreachable():
    publisher = KafkaEventPublisher("localhost:1")                 # nothing runs on port 1
    assert publisher.publish("ST-10001", {"event": "order_paid"}) is False
