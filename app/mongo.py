# mongo.py (#32, #35)
# The connection to MongoDB, the NoSQL (document) database.
# SnackTrack keeps orders and money in PostgreSQL (tables, transactions, exact numbers),
# and keeps NOTIFICATIONS and ORDER TIMELINES in MongoDB, because they are:
#   - written often, read by one customer, and never joined with other data
#   - free-form documents (a timeline is just a list of steps that grows)
#   - short-lived: notifications delete themselves after 30 days (TTL index below)
# Using two databases for two kinds of data is called "polyglot persistence".

from pymongo import ASCENDING, DESCENDING, MongoClient
from pymongo.database import Database

from app.config import settings

NOTIFICATION_DAYS = 30


# Connect and return SnackTrack's database. MongoDB creates the database and its
# collections (its "tables") by itself the first time something is saved in them.
def get_mongo_database() -> Database:
    # serverSelectionTimeoutMS: give up after 2 s if MongoDB isn't running, instead of 30 s
    # tz_aware=True: times come back WITH their time zone (UTC), like PostgreSQL times do
    client = MongoClient(settings.mongo_url, serverSelectionTimeoutMS=2000, tz_aware=True)
    return client[settings.mongo_db_name]


# Indexes, made once when the notification consumer starts (making one that already
# exists does nothing, so this is safe to run every time)
def create_indexes(db: Database):
    # TTL index: MongoDB itself deletes each notification 30 days after its created_at
    db.notifications.create_index("created_at",
                                  expireAfterSeconds=NOTIFICATION_DAYS * 24 * 60 * 60)
    # The bell asks "this customer's notifications, newest first", so index exactly that
    db.notifications.create_index([("user_id", ASCENDING), ("created_at", DESCENDING)])
