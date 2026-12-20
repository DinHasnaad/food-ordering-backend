# test_emails.py
# Checks the order email rules (app/services/email_service.py) with fakes:
# no PostgreSQL, no MongoDB and no Mailpit needed.

from datetime import datetime, timezone
from decimal import Decimal
from types import SimpleNamespace

import pytest

from app.email_sender import EmailSendError
from app.services.email_service import EmailService

# 13:05 UTC in December = 13:05 UK time (no summer time)
PROMISED_AT = datetime(2026, 12, 20, 13, 5, tzinfo=timezone.utc)


def make_order():
    items = [SimpleNamespace(quantity=2, name="Chicken Shawarma Wrap", size_name="Large",
                             line_total=Decimal("13.00")),
             SimpleNamespace(quantity=1, name="Cheesy Chips", size_name=None,
                             line_total=Decimal("3.50"))]
    return SimpleNamespace(id=23, user_id=4, items=items,
                           restaurant=SimpleNamespace(name="Ayla's Grill"),
                           items_subtotal=Decimal("16.50"), service_fee=Decimal("0.83"),
                           delivery_fee=Decimal("1.99"), surcharge=Decimal("0"),
                           total=Decimal("19.32"), promised_at=PROMISED_AT,
                           estimated_delivery_at=PROMISED_AT,
                           delivery_address_line="55 Auckland Road", delivery_postcode="IG1 4SF")


class FakeOrderRepository:
    def get_by_id(self, order_id):
        return make_order() if order_id == 23 else None


class FakeUserRepository:
    def get_by_id(self, user_id):
        return SimpleNamespace(id=4, email="sam@example.com", full_name="Sam")


# Fake "sent_emails" collection: a set of keys
class FakeSentEmailRepository:
    def __init__(self):
        self.keys = set()

    def was_sent(self, key):
        return key in self.keys

    def mark_sent(self, key, to, subject, sent_at):
        self.keys.add(key)


# Fake Mailpit: remembers every email; can pretend the email server is down
class FakeSender:
    def __init__(self, down=False):
        self.down = down
        self.sent = []

    def send(self, to, subject, text, html):
        if self.down:
            raise EmailSendError("Mailpit is not running")
        self.sent.append({"to": to, "subject": subject, "text": text, "html": html})


def make_service(down=False):
    return EmailService(FakeOrderRepository(), FakeUserRepository(), FakeSentEmailRepository(),
                        FakeSender(down), "http://localhost:5173")


PAID = {"event": "order_paid", "order_id": 23, "order_number": "ST-10023"}
DELIVERED = {"event": "order_delivered", "status": "delivered", "order_id": 23,
             "order_number": "ST-10023"}


# Rules 1, 2, 4: order_paid -> "Order confirmed" to the customer's address from PostgreSQL,
# with the dishes, the total, the UK time and a link to the order page
def test_paid_event_sends_order_confirmed():
    service = make_service()
    assert service.handle_event(PAID) is True
    email = service.sender.sent[0]
    assert email["to"] == "sam@example.com"
    assert email["subject"] == "Order ST-10023 confirmed - Ayla's Grill"
    assert "2 x Chicken Shawarma Wrap (Large)  £13.00" in email["text"]
    assert "Total paid: £19.32" in email["text"]
    assert "Expected at: 13:05" in email["text"]
    assert "http://localhost:5173/orders/23" in email["text"]
    assert "Ayla&#x27;s Grill" in email["html"]      # escape() made the ' safe in HTML


# Rule 1: order_delivered -> "Delivered" with a link to rate the restaurant
def test_delivered_event_sends_delivered_email():
    service = make_service()
    assert service.handle_event(DELIVERED) is True
    email = service.sender.sent[0]
    assert email["subject"] == "Order ST-10023 delivered - enjoy!"
    assert "delivered at 13:05" in email["text"]
    assert "Rate Ayla's Grill" in email["text"]


# Rule 1: other events (preparing, out for delivery, cancelled...) send nothing
def test_other_events_send_nothing():
    service = make_service()
    for name in ("order_preparing", "order_out_for_delivery", "order_cancelled"):
        assert service.handle_event({"event": name, "order_id": 23}) is False
    assert service.sender.sent == []


# Rule 3: the same event read twice -> only ONE email
def test_same_event_twice_sends_one_email():
    service = make_service()
    service.handle_event(PAID)
    assert service.handle_event(PAID) is False
    assert len(service.sender.sent) == 1


# Rule 2: an order that isn't in PostgreSQL -> nothing sent, no error
def test_unknown_order_sends_nothing():
    service = make_service()
    assert service.handle_event({"event": "order_paid", "order_id": 999}) is False


# Rule 5: email server down -> the error goes up (so the runner retries) and the email
# is NOT marked as sent, so it is sent when the event is tried again
def test_send_failure_is_not_marked_as_sent():
    service = make_service(down=True)
    with pytest.raises(EmailSendError):
        service.handle_event(PAID)
    assert service.sent_repo.keys == set()
    service.sender.down = False                 # Mailpit is back
    assert service.handle_event(PAID) is True
