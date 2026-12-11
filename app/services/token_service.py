# token_service.py
# The RULES for refresh tokens:
#   create_refresh_token -> make a new 7-day refresh token for a user
#   refresh              -> swap a good refresh token for a NEW access token + NEW refresh token
#   log_out              -> revoke (cancel) a refresh token

import hashlib                                   # makes the SHA-256 hash of a token
import secrets                                   # makes long random tokens that can't be guessed
from datetime import datetime, timedelta, timezone

from app.config import settings
from app.models.refresh_token import RefreshToken
from app.security import create_access_token


# Raised when a refresh token is unknown, revoked or expired (the route turns it into 401)
class InvalidRefreshTokenError(Exception):
    pass


# Turn a token into its SHA-256 hash (64 letters/numbers). The same token always gives the same hash.
def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


class TokenService:
    # Given TWO repositories: refresh tokens, and users (to read the user's role)
    def __init__(self, token_repo, user_repo):
        self.token_repo = token_repo
        self.user_repo = user_repo

    def create_refresh_token(self, user_id: int) -> str:
        token = secrets.token_urlsafe(32)        # random text, e.g. "q3Xz...". Only the browser keeps this.
        row = RefreshToken(
            user_id=user_id,
            token_hash=hash_token(token),        # the database only keeps the hash
            expires_at=datetime.now(timezone.utc) + timedelta(days=settings.refresh_token_days),
            revoked=False,
        )
        self.token_repo.add(row)
        return token

    # Returns (new access token, new refresh token)
    def refresh(self, refresh_token: str) -> tuple[str, str]:
        row = self.token_repo.get_by_hash(hash_token(refresh_token))

        # RULE 1: the token must exist, not be revoked, and not be expired
        if row is None or row.revoked or row.expires_at < datetime.now(timezone.utc):
            raise InvalidRefreshTokenError("Please log in again")

        # RULE 2: ROTATION. The old refresh token is used up and stops working.
        row.revoked = True
        self.token_repo.update(row)

        user = self.user_repo.get_by_id(row.user_id)
        if user is None:
            raise InvalidRefreshTokenError("Please log in again")

        # A fresh pair of tokens
        return create_access_token(user.id, user.role), self.create_refresh_token(user.id)

    def log_out(self, refresh_token: str) -> None:
        row = self.token_repo.get_by_hash(hash_token(refresh_token))
        # RULE 3: revoke it. If it's unknown or already revoked, there's nothing to do.
        if row is not None and not row.revoked:
            row.revoked = True
            self.token_repo.update(row)
