# google_auth.py
# Checks a Google ID token with Google's own library (google-auth).

from google.auth.transport import requests as google_requests
from google.oauth2 import id_token

from app.config import settings


# Asks Google: is this token real, not expired, and made for OUR Client ID?
# Returns the details inside it (email, name, "sub" = the Google account id).
# If anything is wrong, Google's library raises ValueError.
def verify_google_token(credential: str) -> dict:
    return id_token.verify_oauth2_token(
        credential,                    # the token from the browser
        google_requests.Request(),     # used to download Google's public keys
        settings.google_client_id,     # our Client ID, from .env
    )