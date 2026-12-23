# refresh_token_repository.py
# The ONLY place that reads or writes the "refresh_tokens" table.
# Follows the BaseRepository contract (5 methods) and adds get_by_hash.

from sqlalchemy import select, update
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

    # NEW (#13): log the user out EVERYWHERE (after a password reset).
    # UPDATE refresh_tokens SET revoked = true WHERE user_id = ? AND revoked = false
    def revoke_all_for_user(self, user_id: int):
        self.db.execute(update(RefreshToken)
                        .where(RefreshToken.user_id == user_id, RefreshToken.revoked.is_(False))
                        .values(revoked=True))
        self.db.commit()

    # SELECT * FROM refresh_tokens WHERE token_hash = ?   (None if not found)
    def get_by_hash(self, token_hash: str):
        return self.db.scalars(select(RefreshToken).where(RefreshToken.token_hash == token_hash)).first()
