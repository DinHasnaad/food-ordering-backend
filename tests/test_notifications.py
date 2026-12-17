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
                           "message": message, "read": False, "created_at": created_at})

    # NEW (#35): the same filters as the real MongoDB queries, on the list
    def count_unread(self, user_id):
        return len([n for n in self.added if n["user_id"] == user_id and not n["read"]])

    def list_for_user(self, user_id, limit=20):
        mine = [dict(n) for n in self.added if n["user_id"] == user_id]
        return sorted(mine, key=lambda n: n["created_at"], reverse=True)[:limit]

    def mark_all_read(self, user_id):
        for note in self.added:
            if note["user_id"] == user_id:
                note["read"] = True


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


# Helper for the bell tests: order ST-10011 for customer 4 goes paid -> preparing,
# and someone else (customer 9) has order ST-10012
def service_with_two_customers():
    service = make_service()
    service.handle_event(PAID)
    service.handle_event(PREPARING)
    service.handle_event({**PAID, "order_number": "ST-10012", "user_id": 9})
    return service


# Rule 6 (#35): the bell shows the unread count and MY notifications, newest first,
# each with its order id for the link
def test_bell_shows_unread_count_newest_first():
    bell = service_with_two_customers().bell(4)
    assert bell["unread_count"] == 2
    assert [n["message"] for n in bell["notifications"]] == [
        "Alya's Grill has started your order.",
        "Order ST-10011 confirmed. Alya's Grill has your order."]
    assert bell["notifications"][0]["order_id"] == 11


# Rule 6: a customer never sees another customer's notifications
def test_bell_only_shows_my_notifications():
    bell = service_with_two_customers().bell(9)
    assert bell["unread_count"] == 1
    assert [n["order_number"] for n in bell["notifications"]] == ["ST-10012"]


# Rule 7: opening the bell marks MY notifications as read -> count 0, others untouched
def test_mark_all_read_sets_count_to_zero():
    service = service_with_two_customers()
    service.mark_all_read(4)
    assert service.bell(4)["unread_count"] == 0
    assert len(service.bell(4)["notifications"]) == 2      # still listed, just read
    assert service.bell(9)["unread_count"] == 1


# Rule 5 + 6: MongoDB down -> the bell shows 0 and an empty list instead of an error
def test_bell_when_mongodb_down():
    from pymongo.errors import ServerSelectionTimeoutError

    class BrokenRepository:
        def count_unread(self, user_id):
            raise ServerSelectionTimeoutError("MongoDB is not running")

    service = NotificationService(BrokenRepository(), FakeTimelineRepository())
    assert service.bell(4) == {"unread_count": 0, "notifications": []}
