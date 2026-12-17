# notification_service.py (#32, #35)
# The business rules for what the notification consumer writes to MongoDB.
#
# Rule 1: only order events with a customer are handled (order_paid, order_preparing,
#         order_out_for_delivery, order_delivered); anything else is ignored
# Rule 2: each status goes into the order's timeline ONCE, so reading the same event
#         twice (Kafka can deliver an event again after a restart) adds nothing
# Rule 3: each NEW step also creates one notification for the bell, with a friendly message
# Rule 4: notifications delete themselves after 30 days (the TTL index in app/mongo.py)
# Rule 5: reading notifications must never break a page: MongoDB down -> an empty list

import logging
from datetime import datetime

from pymongo.errors import PyMongoError

logger = logging.getLogger(__name__)

# Rule 1 + 3: the events handled, and the message shown in the bell for each one
MESSAGES = {
    "paid": "Order {number} confirmed. {restaurant} has your order.",
    "preparing": "{restaurant} has started your order.",
    "out_for_delivery": "Your food has left {restaurant} and is on its way 🛵",
    "delivered": "Order {number} has been delivered. Enjoy! ⚡",
}


class NotificationService:
    def __init__(self, notification_repo, timeline_repo):
        self.notification_repo = notification_repo
        self.timeline_repo = timeline_repo

    def handle_event(self, event: dict) -> bool:
        # order_paid has no "status" field, so it counts as the "paid" step
        status = "paid" if event.get("event") == "order_paid" else event.get("status")
        # Rule 1: only the 4 order steps, and only with a customer to tell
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
