# test_csrf.py (#12)
# Tests the CSRF rule: sign up, profile update and log out need a valid X-CSRF-Token header.
# No database: the routes get FAKE services, like in test_rate_limits.py.

from datetime import datetime, timedelta, timezone

import jwt
import pytest
from fastapi.testclient import TestClient

from app.config import settings
from app.csrf import make_csrf_token
from app.main import app
from app.routers.users import get_token_service, get_user_service, signup_limiter
from app.security import create_access_token
from app.services.user_service import UserService
from tests.test_user_service import FakeUserRepository

NEW_CUSTOMER = {"email": "sam@example.com", "password": "Password123!", "full_name": "Sam"}


# A pretend TokenService: log out just works (no database)
class FakeTokenService:
    def log_out(self, refresh_token):
        pass


@pytest.fixture
def client():
    repo = FakeUserRepository()
    app.dependency_overrides[get_user_service] = lambda: UserService(repo)
    app.dependency_overrides[get_token_service] = lambda: FakeTokenService()
    signup_limiter.reset()
    yield TestClient(app)
    app.dependency_overrides.clear()
    signup_limiter.reset()


# Rule 1: GET /api/auth/csrf-token gives a token
def test_get_csrf_token(client):
    response = client.get("/api/auth/csrf-token")
    assert response.status_code == 200
    assert response.json()["csrf_token"] != ""


# Rule 2: sign up WITHOUT a token -> 403, and nobody is created
def test_signup_without_csrf_token_gets_403(client):
    response = client.post("/api/auth/signup", json=NEW_CUSTOMER)
    assert response.status_code == 403
    assert "CSRF" in response.json()["detail"]


# Rule 1 + 2: sign up WITH a token from /csrf-token -> works (201)
def test_signup_with_csrf_token_works(client):
    token = client.get("/api/auth/csrf-token").json()["csrf_token"]
    response = client.post("/api/auth/signup", json=NEW_CUSTOMER, headers={"X-CSRF-Token": token})
    assert response.status_code == 201


# Rule 2: a made-up token -> 403
def test_fake_csrf_token_gets_403(client):
    response = client.post("/api/auth/signup", json=NEW_CUSTOMER, headers={"X-CSRF-Token": "made-up"})
    assert response.status_code == 403


# Rule 2: an expired token -> 403
def test_expired_csrf_token_gets_403(client):
    old = jwt.encode({"type": "csrf", "exp": datetime.now(timezone.utc) - timedelta(minutes=1)},
                     settings.jwt_secret_key, algorithm=settings.jwt_algorithm)
    response = client.post("/api/auth/signup", json=NEW_CUSTOMER, headers={"X-CSRF-Token": old})
    assert response.status_code == 403


# Rule 2: a LOGIN token is signed with the same key but is not a CSRF token -> 403
def test_login_token_is_not_a_csrf_token(client):
    login_token = create_access_token(1, "customer")
    response = client.post("/api/auth/signup", json=NEW_CUSTOMER, headers={"X-CSRF-Token": login_token})
    assert response.status_code == 403


# Log out: 403 without a token, 204 with one
def test_logout_needs_csrf_token(client):
    body = {"refresh_token": "anything"}
    assert client.post("/api/auth/logout", json=body).status_code == 403
    response = client.post("/api/auth/logout", json=body, headers={"X-CSRF-Token": make_csrf_token()})
    assert response.status_code == 204


# Profile update: 403 without a token, even when logged in
def test_profile_update_without_csrf_token_gets_403(client):
    login_token = create_access_token(1, "customer")
    response = client.put("/api/users/me", json={"full_name": "Sam"},
                          headers={"Authorization": f"Bearer {login_token}"})
    assert response.status_code == 403
