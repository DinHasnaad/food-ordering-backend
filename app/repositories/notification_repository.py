# notification_repository.py (#32, #35)
# The ONLY place that reads or writes the two MongoDB collections:
#   notifications   - one document per message for the bell, e.g.
#                     {user_id: 4, order_number: "ST-10011", message: "...", read: false,
#                      created_at: <time>}
#   order_timelines - ONE document per order, _id = the order number, with a list of steps:
#                     {_id: "ST-10011", user_id: 4, restaurant_name: "Alya's Grill",
#                      steps: [{status: "paid", at: <time>}, {status: "preparing", ...}]}
# Same repository pattern as the PostgreSQL repositories, just with pymongo instead of SQLAlchemy.

from datetime import datetime

from pymongo import DESCENDING
from pymongo.database import Database


class NotificationRepository:
    def __init__(self, db: Database):
        self.collection = db.notifications

    # insert_one = INSERT one document
    def add(self, user_id: int, order_number: str, message: str, created_at: datetime):
        self.collection.insert_one({"user_id": user_id, "order_number": order_number,
                                    "message": message, "read": False,
                                    "created_at": created_at})

    # find + sort + limit = SELECT ... WHERE user_id = ? ORDER BY created_at DESC LIMIT 20
    # (the bell, #35, will use this)
    def list_for_user(self, user_id: int, limit: int = 20) -> list[dict]:
        return list(self.collection.find({"user_id": user_id})
                    .sort("created_at", DESCENDING).limit(limit))


    # NEW (#35): the red number on the bell
    # count_documents = SELECT COUNT(*) ... WHERE user_id = ? AND read = false
    def count_unread(self, user_id: int) -> int:
        return self.collection.count_documents({"user_id": user_id, "read": False})

    # NEW (#35): opening the bell marks them all as read
    # update_many + $set = UPDATE notifications SET read = true WHERE user_id = ? AND read = false
    def mark_all_read(self, user_id: int):
        self.collection.update_many({"user_id": user_id, "read": False},
                                    {"$set": {"read": True}})

    # NEW (#35): one order's notifications, newest first (the bell message on the order page)
    # find({...}) = SELECT ... WHERE user_id = ? AND order_number = ?
    def list_for_order(self, user_id: int, order_number: str, limit: int = 5) -> list[dict]:
        return list(self.collection.find({"user_id": user_id, "order_number": order_number})
                    .sort("created_at", DESCENDING).limit(limit))


class OrderTimelineRepository:
    def __init__(self, db: Database):
        self.collection = db.order_timelines

    # find_one = SELECT one document by its _id (the order number)
    def get(self, order_number: str) -> dict | None:
        return self.collection.find_one({"_id": order_number})

    # Add one step to the end of the order's list.
    # upsert=True: if this order has no timeline document yet, MongoDB creates it;
    # $setOnInsert fills user and restaurant ONLY when the document is first created;
    # $push adds the step to the "steps" list.
    def add_step(self, order_number: str, user_id: int, restaurant_name: str,
                 status: str, at: datetime):
        self.collection.update_one(
            {"_id": order_number},
            {"$setOnInsert": {"user_id": user_id, "restaurant_name": restaurant_name},
             "$push": {"steps": {"status": status, "at": at}}},
            upsert=True)
