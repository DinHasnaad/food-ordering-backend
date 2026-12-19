# notification_service.py (#32, #35)
# The business rules for what the notification consumer writes to MongoDB.
#
# Rule 1: only order events with a customer are handled (order_paid, order_preparing,
#         order_out_for_delivery, order_delivered, and (#34) order_cancelled);
#         anything else is ignored
# Rule 2: each status goes into the order's timeline ONCE, so reading the same event
#         twice (Kafka can deliver an event again after a restart) adds nothing
# Rule 3: each NEW step also creates one notification for the bell, with a friendly message
# Rule 4: notifications delete themselves after 30 days (the TTL index in app/mongo.py)
# Rule 5: reading notifications must never break a page: MongoDB down -> an empty list
# Rule 6 (#35): the bell shows ONLY this customer's notifications, newest first,
#         with the number still unread (every query is filtered by user_id)
# Rule 7 (#35): opening the bell marks this customer's notifications as read (count -> 0);
#         MongoDB down -> nothing happens, no error

import logging
from datetime import datetime

from pymongo.errors import PyMongoError

from app.models.order import order_id_from_number

logger = logging.getLogger(__name__)

# Rule 1 + 3: the events handled, and the message shown in the bell for each one
MESSAGES = {
    "paid": "Order {number} confirmed. {restaurant} has your order.",
    "preparing": "{restaurant} has started your order.",
    "out_for_delivery": "Your food has left {restaurant} and is on its way 🛵",
    "delivered": "Order {number} has been delivered. Enjoy! ⚡",
    # NEW (#34)
    "cancelled": "Order {number} was cancelled. Your money is on its way back to your card.",
}


class NotificationService:
    def __init__(self, notification_repo, timeline_repo):
        self.notification_repo = notification_repo
        self.timeline_repo = timeline_repo

    def handle_event(self, event: dict) -> bool:
        # order_paid has no "status" field, so it counts as the "paid" step
        status = "paid" if event.get("event") == "order_paid" else event.get("status")
        # Rule 1: only the order steps listed in MESSAGES, and only with a customer to tell
        if status not in MESSAGES or "user_id" not in event:
            return False
        number = event["order_number"]
        # order_paid carries paid_at; the status events carry "at"
        at = datetime.fromisoformat(event.get("at") or event["paid_at"])

        # Rule 2: this step already in the timeline? Then this is a repeat: do nothing
        timeline = self.timeline_repo.get(number)
        if timeline and any(step["status"] == status for step in timeline["steps"]):
            return False
        self.timeline_repo.add_step(number, event["user_id"], event["restaurant_name"],
                                    status, at)

        # Rule 3: one notification for the bell
        message = MESSAGES[status].format(number=number, restaurant=event["restaurant_name"])
        self.notification_repo.add(event["user_id"], number, message, at)
        return True

    # NEW (#35): the latest notifications for one order, newest first (already checked
    # by the caller that the order belongs to this customer).
    # Rule 5: if MongoDB can't be reached, log it and return [] so the order page still shows.
    def latest_for_order(self, user_id: int, order_number: str) -> list[dict]:
        try:
            return self.notification_repo.list_for_order(user_id, order_number)
        except PyMongoError as error:
            logger.error("Could not read notifications for %s: %s", order_number, error)
            return []

    # NEW (#35) Rule 6: what the bell needs: the unread count + the latest notifications.
    # Each one also gets its order id, so the bell can link to that order's page.
    # Rule 5: MongoDB down -> count 0 and an empty list (the navbar must never break).
    def bell(self, user_id: int) -> dict:
        try:
            unread = self.notification_repo.count_unread(user_id)
            latest = self.notification_repo.list_for_user(user_id)
        except PyMongoError as error:
            logger.error("Could not read the bell for user %s: %s", user_id, error)
            return {"unread_count": 0, "notifications": []}
        for note in latest:
            note["order_id"] = order_id_from_number(note["order_number"])
        return {"unread_count": unread, "notifications": latest}

    # NEW (#35) Rule 7: the customer opened the bell -> all their notifications are read
    def mark_all_read(self, user_id: int):
        try:
            self.notification_repo.mark_all_read(user_id)
        except PyMongoError as error:
            logger.error("Could not mark notifications read for user %s: %s", user_id, error)
