# mongo.py (notification-service)
# The connection to this service's OWN database in MongoDB.
# "Database per service": only this service reads or writes snacktrack_notifications.
# The main API never touches it; it only sends events to Kafka.

from pymongo import ASCENDING, DESCENDING, MongoClient
from pymongo.database import Database

from notifications.config import settings

NOTIFICATION_DAYS = 30


# Connect and return this service's database. MongoDB creates the database and its
# collections by itself the first time something is saved in them.
def get_mongo_database() -> Database:
    # serverSelectionTimeoutMS: give up after 2 s if MongoDB isn't running, instead of 30 s
    # tz_aware=True: times come back WITH their time zone (UTC)
    client = MongoClient(settings.mongo_url, serverSelectionTimeoutMS=2000, tz_aware=True)
    return client[settings.mongo_db_name]


# Indexes, made once when the service starts (making one that already exists does nothing)
def create_indexes(db: Database):
    # Rule 4 (TTL index): MongoDB itself deletes each notification 30 days after created_at
    db.notifications.create_index("created_at",
                                  expireAfterSeconds=NOTIFICATION_DAYS * 24 * 60 * 60)
    # The bell asks "this customer's notifications, newest first", so index exactly that
    db.notifications.create_index([("user_id", ASCENDING), ("created_at", DESCENDING)])
