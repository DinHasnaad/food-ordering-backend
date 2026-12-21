# dependencies.py
# Reusable checks that routes can ask for with Depends(...):
#   get_current_user -> reads the JWT and says who is calling (401 if no or bad token)
#   require_role     -> only lets certain roles through (403 if the role is wrong)

import jwt
from fastapi import Depends, HTTPException
from fastapi.security import OAuth2PasswordBearer

from app.config import settings

# Tells FastAPI: the token arrives in the header "Authorization: Bearer <token>",
# and people get a token from /api/auth/login (this also adds the Authorize button in /docs)
oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/api/auth/login")


def get_current_user(token: str = Depends(oauth2_scheme)) -> dict:
    try:
        # Check the signature and expiry, then read what's inside
        payload = jwt.decode(token, settings.jwt_secret_key, algorithms=[settings.jwt_algorithm])
    except jwt.InvalidTokenError:
        # Fake, changed or expired token. 401 = "we don't know who you are"
        raise HTTPException(status_code=401, detail="Not logged in or token expired",
                            headers={"WWW-Authenticate": "Bearer"})
    # Return the user's id and role from inside the token
    return {"id": int(payload["sub"]), "role": payload["role"]}


# require_role("admin") BUILDS and returns a check function that only lets admins through.
# We use a function that returns a function so each route can name its own roles,
# e.g. require_role("admin") or require_role("restaurant_owner", "admin").
def require_role(*allowed_roles: str):
    def check_role(user: dict = Depends(get_current_user)) -> dict:
        if user["role"] not in allowed_roles:
            # 403 = "we know who you are, but you're not allowed to do this"
            raise HTTPException(status_code=403, detail="You are not allowed to do this")
        return user
    return check_role

# NEW (RAG step R3): like get_current_user, but a guest is allowed. Returns the user, or None
# when there is NO token, instead of answering 401. Used by the assistant:
# anyone can ask about dishes and policies, only logged-in customers can ask about their order.
# CHANGED (R4): a token that IS sent but has expired (or is fake) now gets 401, like
# get_current_user. The chat panel then quietly refreshes the token and asks again
# (authFetch in the frontend), instead of the customer being treated as a guest after
# 15 minutes and told to log in while they are logged in.
optional_oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/api/auth/login", auto_error=False)


def get_optional_user(token: str | None = Depends(optional_oauth2_scheme)) -> dict | None:
    if not token:
        return None
    return get_current_user(token)      # CHANGED (R4): 401 for an expired or fake token
