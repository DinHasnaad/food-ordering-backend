# sent_email_repository.py
# The ONLY place that reads or writes the MongoDB collection "sent_emails".
# One document per email already sent, so the same email is never sent twice:
#   {_id: "ST-10023:confirmed", to: "...", subject: "...", sent_at: <time>}
# _id is MongoDB's primary key, so the same order + email type can only be saved once.

from datetime import datetime

from pymongo.database import Database


class SentEmailRepository:
    def __init__(self, db: Database):
        self.collection = db.sent_emails

    # Was this email (e.g. "ST-10023:confirmed") already sent?
    def was_sent(self, key: str) -> bool:
        return self.collection.find_one({"_id": key}) is not None

    # Remember that it was sent (upsert = insert, or do nothing new if it is already there)
    def mark_sent(self, key: str, to: str, subject: str, sent_at: datetime):
        self.collection.update_one(
            {"_id": key},
            {"$setOnInsert": {"to": to, "subject": subject, "sent_at": sent_at}},
            upsert=True,
        )
