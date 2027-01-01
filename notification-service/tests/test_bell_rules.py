# test_bell_rules.py (notification-service)
# Checks the business rules in notifications/service.py with fake repositories.

from fakes import (CANCELLED, PAID, PREPARING, DownRepository, FakeNotificationRepository,
                   FakeTimelineRepository)
from notifications.service import NotificationService


def make_service():
    return NotificationService(FakeNotificationRepository(), FakeTimelineRepository())


# Rules 1 + 3: order_paid -> a "paid" step in the timeline + a notification for the bell
def test_paid_event_adds_timeline_step_and_notification():
    service = make_service()
    assert service.handle_event(PAID) is True
    assert service.timeline_repo.get("ST-10011")["steps"][0]["status"] == "paid"
    note = service.notification_repo.added[0]
    assert note["user_id"] == 4
    assert note["message"] == "Order ST-10011 confirmed. Alya's Grill has your order."


# Rule 1: the steps build up in order in ONE timeline document
def test_timeline_grows_one_step_per_event():
    service = make_service()
    service.handle_event(PAID)
    service.handle_event(PREPARING)
    steps = service.timeline_repo.get("ST-10011")["steps"]
    assert [step["status"] for step in steps] == ["paid", "preparing"]


# Rule 1: a cancelled order also tells the customer their money is coming back
def test_cancelled_event_message():
    service = make_service()
    service.handle_event(CANCELLED)
    assert "money is on its way back" in service.notification_repo.added[0]["message"]


# Rule 2: the same event read twice -> no second step, no second notification
def test_repeated_event_is_ignored():
    service = make_service()
    service.handle_event(PAID)
    assert service.handle_event(PAID) is False
    assert len(service.timeline_repo.get("ST-10011")["steps"]) == 1
    assert len(service.notification_repo.added) == 1


# Rule 1: an event that isn't an order step (or has no customer) is ignored
def test_other_events_are_ignored():
    service = make_service()
    assert service.handle_event({"event": "menu_changed"}) is False
    no_customer = {k: v for k, v in PAID.items() if k != "user_id"}
    assert service.handle_event({**no_customer, "order_number": "ST-10099"}) is False


# Rule 6: the bell shows only MY notifications, newest first, with the unread count
# and each one's order id (for the link)
def test_bell_shows_only_my_notifications():
    service = make_service()
    service.handle_event(PAID)
    service.handle_event(PREPARING)
    service.handle_event({**PAID, "order_number": "ST-10020", "user_id": 9})
    bell = service.bell(4)
    assert bell["unread_count"] == 2
    assert [n["order_id"] for n in bell["notifications"]] == [11, 11]
    assert bell["notifications"][0]["message"] == "Alya's Grill has started your order."


# Rule 7: opening the bell marks my notifications as read (count -> 0)
def test_mark_all_read():
    service = make_service()
    service.handle_event(PAID)
    service.mark_all_read(4)
    assert service.bell(4)["unread_count"] == 0


# Rule 6: one order's notifications need the order id AND my user id
def test_latest_for_order_is_mine_only():
    service = make_service()
    service.handle_event(PAID)
    assert len(service.latest_for_order(4, 11)) == 1
    assert service.latest_for_order(9, 11) == []          # someone else's order


# Rule 5: MongoDB down -> empty bell and empty list, never an error
def test_mongodb_down_never_breaks_a_page():
    service = NotificationService(DownRepository(), DownRepository())
    assert service.bell(4) == {"unread_count": 0, "notifications": []}
    assert service.latest_for_order(4, 11) == []
    service.mark_all_read(4)                                # no error
