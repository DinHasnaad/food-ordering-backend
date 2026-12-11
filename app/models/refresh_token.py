# refresh_token.py (model)
# The refresh_tokens table: one row for every refresh token we have given out.
# We keep them in the database so we can REVOKE (cancel) one at log out.

from sqlalchemy import Boolean, Column, DateTime, ForeignKey, Integer, String, func

from app.database import Base


class RefreshToken(Base):
    __tablename__ = "refresh_tokens"

    id = Column(Integer, primary_key=True)
    # Which user this token belongs to (links to users.id)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    # We save a HASH of the token, never the token itself (like passwords).
    # If someone read the database, they still couldn't use the tokens.
    token_hash = Column(String(64), unique=True, nullable=False, index=True)
    expires_at = Column(DateTime(timezone=True), nullable=False)     # 7 days after it was made
    revoked = Column(Boolean, nullable=False, server_default="false")  # True = cancelled
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
