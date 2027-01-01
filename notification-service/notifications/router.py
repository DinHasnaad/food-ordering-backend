# router.py (notification-service)
# This service's API (port 8001):
#   GET  /api/notifications                 -> the bell: unread count + my latest notifications
#   POST /api/notifications/read            -> mark all my notifications as read (count -> 0)
#   GET  /api/notifications/order/{order_id} -> one order's notifications (the order page)
# All three need a login and only ever use MY user id (Rule 6).
#
# No CSRF check on the POST: the login token travels in the Authorization HEADER (not a
# cookie), and another website can't make a browser add that header by itself.

from fastapi import APIRouter, Depends, Response

from notifications.auth import get_current_user
from notifications.mongo import get_mongo_database
from notifications.repository import NotificationRepository, OrderTimelineRepository
from notifications.schemas import BellOut, OrderNotificationOut
from notifications.service import NotificationService

router = APIRouter(prefix="/api/notifications", tags=["Notifications"])

# ONE MongoDB connection for the whole service (MongoClient keeps a pool of connections)
mongo_db = get_mongo_database()


# Dependency: the service with the real MongoDB repositories (tests swap in fakes)
def get_notification_service() -> NotificationService:
    return NotificationService(NotificationRepository(mongo_db), OrderTimelineRepository(mongo_db))


# GET /api/notifications
@router.get("", response_model=BellOut)
def my_notifications(user: dict = Depends(get_current_user),
                     service: NotificationService = Depends(get_notification_service)):
    return service.bell(user["id"])


# POST /api/notifications/read -> 204 No Content (nothing to send back)
@router.post("/read", status_code=204)
def mark_read(user: dict = Depends(get_current_user),
              service: NotificationService = Depends(get_notification_service)):
    service.mark_all_read(user["id"])
    return Response(status_code=204)


# GET /api/notifications/order/12 -> order 12's notifications, newest first.
# Someone else's order simply gives [] (every query is filtered by MY user id).
@router.get("/order/{order_id}", response_model=list[OrderNotificationOut])
def order_notifications(order_id: int, user: dict = Depends(get_current_user),
                        service: NotificationService = Depends(get_notification_service)):
    return service.latest_for_order(user["id"], order_id)
