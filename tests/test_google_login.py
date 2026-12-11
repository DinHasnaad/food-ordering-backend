# test_google_login.py
# Tests Google log in. No real Google and no database:
# we pretend Google already checked the token and gave us these details.

import jwt
from fastapi.testclient import TestClient

from app.config import settings
from app.main import app
from app.schemas.user import UserCreate
from app.services.user_service import UserService
from tests.test_user_service import FakeUserRepository    # reuse the fake list-based repository


# What Google's library returns after checking a real token (only the parts we use)
GOOGLE_INFO = {"email": "Sam@Gmail.com", "name": "Sam Taylor", "sub": "google-123"}


# Test: first Google login creates a customer with no password
def test_first_google_login_creates_customer():
    repo = FakeUserRepository()
    service = UserService(repo)
    token = service.google_log_in(GOOGLE_INFO)

    assert len(repo.users) == 1
    user = repo.users[0]
    assert user.email == "sam@gmail.com"          # stored in lower case
    assert user.hashed_password is None            # no password for Google users
    assert user.google_id == "google-123"
    payload = jwt.decode(token, settings.jwt_secret_key, algorithms=[settings.jwt_algorithm])
    assert payload["role"] == "customer"


# Test: logging in with Google again does NOT make a second account
def test_returning_google_user_is_not_duplicated():
    repo = FakeUserRepository()
    service = UserService(repo)
    service.google_log_in(GOOGLE_INFO)
    service.google_log_in(GOOGLE_INFO)
    assert len(repo.users) == 1


# Test: someone who signed up with email first gets Google linked to the SAME account
def test_google_links_to_existing_email_account():
    repo = FakeUserRepository()
    service = UserService(repo)
    service.sign_up(UserCreate(email="sam@gmail.com", password="Password123!", full_name="Sam Taylor", phone="07700900123"))

    service.google_log_in(GOOGLE_INFO)

    assert len(repo.users) == 1                    # still one account
    assert repo.users[0].google_id == "google-123"  # now linked to Google
    assert repo.users[0].hashed_password is not None  # their password still works


# Test: a fake token sent to the real route gets 401
def test_fake_google_token_returns_401():
    client = TestClient(app)
    response = client.post("/api/auth/google", json={"credential": "not-a-real-token"})
    assert response.status_code == 401
    assert response.json()["detail"] == "Invalid Google token"
