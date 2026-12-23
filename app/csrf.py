# csrf.py (#12)
# CSRF = Cross-Site Request Forgery: a BAD website tricks a logged-in customer's browser
# into sending a request to OUR API (e.g. "log out" or "change my profile").
#
# How we block it (a "signed token in a custom header"):
#   1. The React app asks GET /api/auth/csrf-token and gets a token back in JSON.
#   2. Every request that CHANGES data (sign up, profile update, log out) must send that
#      token in the header  X-CSRF-Token.  No token or a wrong one -> 403 Forbidden.
#
# Why a bad website can't get past this:
#   - A plain HTML <form> on another site cannot add custom headers at all.
#   - JavaScript on another site that adds X-CSRF-Token makes the browser ask our API
#     first (a CORS "preflight"), and CORS only allows OUR frontend, so it is refused.
#   - The bad site can't READ our GET /csrf-token answer either (CORS again).
#
# The token is a small JWT signed with our secret key (PyJWT, like the login tokens):
# nobody can make a valid one without the key, and it says "type": "csrf" so a
# login token can't be used as a CSRF token. It runs out after 12 hours.
# No database or cookie needed: the signature is enough to check it.

import secrets
from datetime import datetime, timedelta, timezone

import jwt
from fastapi import Header, HTTPException

from app.config import settings

CSRF_TOKEN_HOURS = 12


# Rule 1: make a new token: random part (so every token is different) + type + expiry, signed
def make_csrf_token() -> str:
    payload = {
        "type": "csrf",
        "nonce": secrets.token_hex(8),       # 16 random characters
        "exp": datetime.now(timezone.utc) + timedelta(hours=CSRF_TOKEN_HOURS),
    }
    return jwt.encode(payload, settings.jwt_secret_key, algorithm=settings.jwt_algorithm)


# Rule 2: DEPENDENCY for routes that change data. FastAPI reads the X-CSRF-Token header
# (Header(None) = None if it is missing). Missing, fake, expired or not a CSRF token -> 403.
def verify_csrf(x_csrf_token: str | None = Header(default=None)):
    if x_csrf_token is None:
        raise HTTPException(status_code=403, detail="Missing CSRF token. Please refresh the page and try again.")
    try:
        payload = jwt.decode(x_csrf_token, settings.jwt_secret_key, algorithms=[settings.jwt_algorithm])
    except jwt.PyJWTError:                    # wrong signature, broken text or expired
        raise HTTPException(status_code=403, detail="Invalid CSRF token. Please refresh the page and try again.")
    if payload.get("type") != "csrf":         # e.g. someone sent a LOGIN token instead
        raise HTTPException(status_code=403, detail="Invalid CSRF token. Please refresh the page and try again.")
