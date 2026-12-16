# notifications.py (#32, #35)
# Reads EVERY order event and writes to MongoDB:
#   - a notification document for the customer's bell
#   - a step in the order's timeline document
# It is a separate consumer GROUP from the status mover, so both get every event,
# and if this one is stopped, orders still move (it catches up when it starts again).
# Run it in its own terminal (with the venv active):  python -m consumers.notifications

from app.mongo import create_indexes, get_mongo_database
from app.repositories.notification_repository import (NotificationRepository,
                                                      OrderTimelineRepository)
from app.services.notification_service import NotificationService
from consumers.runner import run

db = get_mongo_database()
service = NotificationService(NotificationRepository(db), OrderTimelineRepository(db))


def handle(event: dict):
    service.handle_event(event)


if __name__ == "__main__":
    create_indexes(db)          # TTL + bell index (safe to run every time)
    run("notifications", handle)
