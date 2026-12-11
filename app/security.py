# security.py
# Small helper functions for logging in:
#   verify_password      -> is the typed password the same as the saved hash?
#   create_access_token  -> make a signed JWT that says who the user is

from datetime import datetime, timedelta, timezone

import bcrypt       # password hashing (same library as sign up)
import jwt          # PyJWT: makes and reads JWT tokens

from app.config import settings   # secret key, algorithm, minutes (from .env)


def verify_password(plain_password: str, hashed_password: str) -> bool:
    # bcrypt hashes the typed password the same way and compares.
    # Returns True if they match, False if not.
    return bcrypt.checkpw(plain_password.encode(), hashed_password.encode())


def create_access_token(user_id: int, role: str) -> str:
    # When the token stops working: now + 15 minutes (from .env)
    expires_at = datetime.now(timezone.utc) + timedelta(minutes=settings.access_token_minutes)

    # The "payload" = the information stored inside the token
    payload = {
        "sub": str(user_id),   # "subject": which user this token belongs to
        "role": role,          # customer / restaurant_owner / admin (needed for #43)
        "exp": expires_at,     # expiry time; PyJWT refuses the token after this
    }

    # Sign the payload with our secret key. Anyone can READ a JWT,
    # but nobody can CHANGE it without the secret, or the signature breaks.
    return jwt.encode(payload, settings.jwt_secret_key, algorithm=settings.jwt_algorithm)

def read_user_id(access_token: str) -> int:
    # Open one of OUR access tokens and return the user id inside it ("sub")
    payload = jwt.decode(access_token, settings.jwt_secret_key, algorithms=[settings.jwt_algorithm])
    return int(payload["sub"])