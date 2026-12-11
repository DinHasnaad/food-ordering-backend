# google_auth.py
# Checks a Google ID token with Google's own library (google-auth).
import requests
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

# Our own "Continue with Google" button gives the browser a one-time CODE (not a token).
# The backend swaps that code with Google for an ID token, using our Client ID + SECRET.
# Only our backend knows the secret, so a stolen code is useless to anyone else.
def id_token_from_code(code: str) -> str:
    response = requests.post(
        "https://oauth2.googleapis.com/token",
        data={
            "code": code,
            "client_id": settings.google_client_id,
            "client_secret": settings.google_client_secret,
            "redirect_uri": "postmessage",            # Google's fixed value for popup sign in
            "grant_type": "authorization_code",       # "I'm swapping a code"
        },
        timeout=10,
    )
    if response.status_code != 200:
        # Fake, used or expired code, or a wrong secret
        raise ValueError("Google refused the code")
    return response.json()["id_token"]