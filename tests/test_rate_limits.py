# test_rate_limits.py (#12)
# Tests the sign-up limit (RateLimiter) and the login limit through the REAL routes.
# No database: the routes get a UserService with the FAKE list-based repository.

import pytest
from fastapi.testclient import TestClient

from app.csrf import make_csrf_token
from app.main import app
from app.rate_limiter import RateLimiter
from app.routers.users import get_token_service, get_user_service, login_limiter, signup_limiter
from app.services.user_service import UserService
from tests.test_login_limiter import FakeClock               # the pretend clock from #4
from tests.test_user_service import FakeUserRepository       # the pretend users table


# Before each test: a fresh fake users table and empty limiters; after it: undo the overrides
@pytest.fixture
def client():
    repo = FakeUserRepository()
    app.dependency_overrides[get_user_service] = lambda: UserService(repo)
    app.dependency_overrides[get_token_service] = lambda: None   # not needed: every login fails
    signup_limiter.reset()
    login_limiter.failures.clear()
    yield TestClient(app)
    app.dependency_overrides.clear()
    signup_limiter.reset()
    login_limiter.failures.clear()


# NEW (#12): sign up now needs a CSRF token, so these tests send one
def csrf_header():
    return {"X-CSRF-Token": make_csrf_token()}


def new_customer(number):
    return {"email": f"sam{number}@example.com", "password": "Password123!", "full_name": "Sam"}


# --- RateLimiter rules, with the fake clock (no real waiting) ---

# Rules 1 + 2: 3 requests are allowed, the 4th within the minute is not
def test_fourth_request_in_a_minute_is_refused():
    limiter = RateLimiter(max_requests=3, clock=FakeClock())
    assert [limiter.allow("1.2.3.4") for _ in range(4)] == [True, True, True, False]


# Rules 1 + 3: after a minute the old requests stop counting, so it works again
def test_allowed_again_after_a_minute():
    clock = FakeClock()
    limiter = RateLimiter(max_requests=3, clock=clock)
    for _ in range(4):
        limiter.allow("1.2.3.4")
    clock.now += 61                              # 61 seconds later
    assert limiter.allow("1.2.3.4") is True


# Each address has its own count
def test_other_addresses_not_limited():
    limiter = RateLimiter(max_requests=3, clock=FakeClock())
    for _ in range(3):
        limiter.allow("1.2.3.4")
    assert limiter.allow("5.6.7.8") is True


# --- Through the real routes (#12 acceptance criteria) ---

# Sign up: 3 new accounts per minute from the same address, the 4th gets 429
def test_fourth_signup_from_same_address_gets_429(client):
    for number in range(3):
        assert client.post("/api/auth/signup", json=new_customer(number), headers=csrf_header()).status_code == 201
    response = client.post("/api/auth/signup", json=new_customer(3), headers=csrf_header())
    assert response.status_code == 429
    assert "wait a minute" in response.json()["detail"]


# Login: 6 logins in a row with a wrong password -> the first 5 get 401, the 6th gets 429
def test_sixth_login_in_a_row_gets_429(client):
    form = {"username": "sam@example.com", "password": "WrongPassword1!"}
    codes = [client.post("/api/auth/login", data=form).status_code for _ in range(6)]
    assert codes == [401, 401, 401, 401, 401, 429]
