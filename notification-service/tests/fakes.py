# fakes.py (notification-service tests)
# Fake MongoDB repositories (lists in memory) with the same methods and the same filters
# as the real ones in notifications/repository.py, so the tests never need MongoDB.


class FakeNotificationRepository:
    def __init__(self):
        self.added = []

    def add(self, user_id, order_number, message, created_at):
        self.added.append({"user_id": user_id, "order_number": order_number,
                           "message": message, "read": False, "created_at": created_at})

    def count_unread(self, user_id):
        return len([n for n in self.added if n["user_id"] == user_id and not n["read"]])

    def list_for_user(self, user_id, limit=20):
        mine = [dict(n) for n in self.added if n["user_id"] == user_id]
        return sorted(mine, key=lambda n: n["created_at"], reverse=True)[:limit]

    def mark_all_read(self, user_id):
        for note in self.added:
            if note["user_id"] == user_id:
                note["read"] = True

    def list_for_order(self, user_id, order_number, limit=5):
        mine = [dict(n) for n in self.added
                if n["user_id"] == user_id and n["order_number"] == order_number]
        return sorted(mine, key=lambda n: n["created_at"], reverse=True)[:limit]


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


# A repository whose every method fails like MongoDB being down (Rule 5)
class DownRepository:
    def __getattr__(self, name):
        def fail(*args, **kwargs):
            from pymongo.errors import ServerSelectionTimeoutError
            raise ServerSelectionTimeoutError("MongoDB is down (test)")
        return fail


# Two example order events, exactly as the main API / status mover send them to Kafka
PAID = {"event": "order_paid", "order_number": "ST-10011", "user_id": 4,
        "restaurant_name": "Alya's Grill", "paid_at": "2026-12-16T14:28:06+00:00"}
PREPARING = {"event": "order_preparing", "status": "preparing", "order_number": "ST-10011",
             "user_id": 4, "restaurant_name": "Alya's Grill", "at": "2026-12-16T14:28:07+00:00"}
CANCELLED = {"event": "order_cancelled", "status": "cancelled", "order_number": "ST-10011",
             "user_id": 4, "restaurant_name": "Alya's Grill", "at": "2026-12-16T14:29:00+00:00"}
