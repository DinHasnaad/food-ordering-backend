# user_repository.py
# The ONLY place that reads or writes the "users" table.
# It follows the BaseRepository contract (the 5 jobs) and adds get_by_email.

from sqlalchemy import select          # builds SELECT queries
from sqlalchemy.orm import Session     # the database connection for one request

from app.models.user import User                     # the users table as a Python class
from app.repositories.base import BaseRepository     # the contract we must follow


class UserRepository(BaseRepository):
    # We are GIVEN a database session; we don't create one here.
    # This makes testing easy: the test can give a fake instead.
    def __init__(self, db: Session):
        self.db = db

    # SELECT * FROM users WHERE id = ?   (returns None if not found)
    def get_by_id(self, item_id: int):
        return self.db.get(User, item_id)

    # SELECT * FROM users   (returns a list of User objects)
    def list(self):
        return self.db.scalars(select(User)).all()

    # INSERT a new user, save it, then reload it so we get the new id
    def add(self, user: User):
        self.db.add(user)
        self.db.commit()       # commit = actually save to the database
        self.db.refresh(user)  # refresh = read back id and created_at
        return user

    # The user object was already changed by the caller; just save it
    def update(self, user: User):
        self.db.commit()
        self.db.refresh(user)
        return user

    # DELETE FROM users WHERE id = ?
    def delete(self, user: User):
        self.db.delete(user)
        self.db.commit()

    # EXTRA job for users only:
    # SELECT * FROM users WHERE email = ?  (used by sign up and login)
    def get_by_email(self, email: str):
        return self.db.scalars(select(User).where(User.email == email)).first()