# test_notifications.py (#32, #35)
# Checks the notification consumer's rules (app/services/notification_service.py)
# with fake MongoDB repositories (lists in memory), so MongoDB doesn't need to be running.

from app.services.notification_service import NotificationService


# Fake notifications collection: remembers every add()
class FakeNotificationRepository:
    def __init__(self):
        self.added = []

    def add(self, user_id, order_number, message, created_at):
        self.added.append({"user_id": user_id, "order_number": order_number,
                           "message": message, "created_at": created_at})


# Fake order_timelines collection: {order_number: document}
class FakeTimelineRepository:
    def __init__(self):
        self.timelines = {}

    def get(self, order_number):
        return self.timelines.get(order_number)

    def add_step(self, order_number, user_id, restaurant_name, status, at):
        timeline = self.timelines.setdefault(order_number, {
            "_id": order_number, "user_id": user_id, "restaurant_name": restaurant_name,
            "steps": []})
        timeline["steps"].append({"status": status, "at": at})


def make_service():
    return NotificationService(FakeNotificationRepository(), FakeTimelineRepository())


PAID = {"event": "order_paid", "order_number": "ST-10011", "user_id": 4,
        "restaurant_name": "Alya's Grill", "paid_at": "2026-12-16T14:28:06+00:00"}
PREPARING = {"event": "order_preparing", "status": "preparing", "order_number": "ST-10011",
             "user_id": 4, "restaurant_name": "Alya's Grill", "at": "2026-12-16T14:28:07+00:00"}


# Rules 1 + 3: order_paid -> "paid" step in the timeline + a notification for the bell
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


# Rule 2: the same event read twice -> no second step, no second notification
def test_repeated_event_is_ignored():
    service = make_service()
    service.handle_event(PAID)
    assert service.handle_event(PAID) is False
    assert len(service.timeline_repo.get("ST-10011")["steps"]) == 1
    assert len(service.notification_repo.added) == 1


# Rule 1: events that aren't one of the 4 steps (or have no customer) are ignored
def test_unknown_event_is_ignored():
    service = make_service()
    assert service.handle_event({"event": "something_else", "order_number": "ST-1"}) is False
    assert service.notification_repo.added == []


# Rule 5: MongoDB down -> the order page gets an empty list instead of an error
def test_mongodb_down_gives_empty_list():
    from pymongo.errors import ServerSelectionTimeoutError

    class BrokenRepository:
        def list_for_order(self, user_id, order_number):
            raise ServerSelectionTimeoutError("MongoDB is not running")

    service = NotificationService(BrokenRepository(), FakeTimelineRepository())
    assert service.latest_for_order(4, "ST-10011") == []
