# refresh_token_repository.py
# The ONLY place that reads or writes the "refresh_tokens" table.
# Follows the BaseRepository contract (5 methods) and adds get_by_hash.

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.refresh_token import RefreshToken
from app.repositories.base import BaseRepository


class RefreshTokenRepository(BaseRepository):
    def __init__(self, db: Session):
        self.db = db

    def get_by_id(self, item_id: int):
        return self.db.get(RefreshToken, item_id)

    def list(self):
        return self.db.scalars(select(RefreshToken)).all()

    def add(self, token: RefreshToken):
        self.db.add(token)
        self.db.commit()
        self.db.refresh(token)
        return token

    def update(self, token: RefreshToken):
        self.db.commit()
        self.db.refresh(token)
        return token

    def delete(self, token: RefreshToken):
        self.db.delete(token)
        self.db.commit()

    # SELECT * FROM refresh_tokens WHERE token_hash = ?   (None if not found)
    def get_by_hash(self, token_hash: str):
        return self.db.scalars(select(RefreshToken).where(RefreshToken.token_hash == token_hash)).first()
