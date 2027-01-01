# auth.py (notification-service)
# Who is calling? This service does NOT log people in (the main API does that).
# It only CHECKS the login token (JWT) the browser sends, using the same secret key.
# A JWT carries the user id inside it and is signed, so this service can trust it
# WITHOUT asking the main API or its database. That keeps the two services independent.

import jwt
from fastapi import Depends, HTTPException
from fastapi.security import OAuth2PasswordBearer

from notifications.config import settings

# Reads "Authorization: Bearer <token>" from the request.
# tokenUrl points to the MAIN API's login (only used by the Swagger "Authorize" button).
oauth2_scheme = OAuth2PasswordBearer(tokenUrl="http://localhost:8000/api/auth/login")


# Returns {"id": 4, "role": "customer"} for a valid token, else 401
def get_current_user(token: str = Depends(oauth2_scheme)) -> dict:
    try:
        # Check the signature and expiry, then read what's inside
        payload = jwt.decode(token, settings.jwt_secret_key, algorithms=[settings.jwt_algorithm])
    except jwt.InvalidTokenError:
        # Fake, changed or expired token (or no JWT_SECRET_KEY in .env). 401 = "not logged in"
        raise HTTPException(status_code=401, detail="Not logged in or token expired",
                            headers={"WWW-Authenticate": "Bearer"})
    return {"id": int(payload["sub"]), "role": payload["role"]}
