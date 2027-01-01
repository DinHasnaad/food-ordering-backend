# mongo.py (#32, #35)
# The connection to MongoDB, the NoSQL (document) database.
# SnackTrack keeps orders and money in PostgreSQL (tables, transactions, exact numbers).
# This API's MongoDB database ("snacktrack") keeps sent_emails: which order emails have
# already gone out, so each email is sent only once (see repositories/sent_email_repository.py).
# Using two databases for two kinds of data is called "polyglot persistence".
# CHANGED (#136): bell notifications and order timelines moved to the notification
# microservice, which has its OWN MongoDB database (snacktrack_notifications).

from pymongo import MongoClient
from pymongo.database import Database

from app.config import settings


# Connect and return SnackTrack's database. MongoDB creates the database and its
# collections (its "tables") by itself the first time something is saved in them.
def get_mongo_database() -> Database:
    # serverSelectionTimeoutMS: give up after 2 s if MongoDB isn't running, instead of 30 s
    # tz_aware=True: times come back WITH their time zone (UTC), like PostgreSQL times do
    client = MongoClient(settings.mongo_url, serverSelectionTimeoutMS=2000, tz_aware=True)
    return client[settings.mongo_db_name]

