# schemas.py (notification-service)
# The SHAPE of what this service's API sends back (Pydantic models).

from datetime import datetime

from pydantic import BaseModel


# One notification on the order page
class OrderNotificationOut(BaseModel):
    message: str
    created_at: datetime


# One notification in the bell's list
class BellNotificationOut(BaseModel):
    order_id: int               # for the link to that order's page
    order_number: str           # e.g. "ST-10012"
    message: str
    read: bool
    created_at: datetime


# The bell: the red number + the latest notifications
class BellOut(BaseModel):
    unread_count: int
    notifications: list[BellNotificationOut]
