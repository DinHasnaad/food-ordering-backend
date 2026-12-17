# notifications.py (routes) (#35)
# The bell 🔔 in the top menu.
#   GET  /api/notifications       -> the unread count + my latest notifications, newest first
#   POST /api/notifications/read  -> mark all my notifications as read (count goes to 0)
# Both need a login, and only ever use MY user id (Rule 6), so nobody sees anyone else's.
# The notifications themselves are written to MongoDB by the Kafka notification consumer.

from fastapi import APIRouter, Depends, Response

from app.dependencies import get_current_user
from app.routers.orders import get_notification_service   # same MongoDB connection
from app.schemas.order import BellOut
from app.services.notification_service import NotificationService

router = APIRouter(prefix="/api/notifications", tags=["Notifications"])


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
