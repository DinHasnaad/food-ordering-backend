# test_password_reset.py (#13)
# Tests the forgot-password RULES with fakes: no Redis, no Mailpit, no database.
# (One last test uses the REAL Redis repository and is skipped if Redis is not running.)

import bcrypt
import pytest
from fastapi.testclient import TestClient

from app.csrf import make_csrf_token
from app.main import app
from app.models.user import User
from app.repositories.reset_code_repository import ResetCodeRepository
from app.routers.users import get_password_reset_service
from app.services.password_reset_service import (CodeError, GoogleAccountError, PasswordResetService,
                                                 TooSoonError, hash_code)
from tests.test_user_service import FakeUserRepository

NEW_PASSWORD = "NewPassword1!"


# A pretend Redis code store: same methods as ResetCodeRepository, kept in dictionaries.
# "expire()" lets a test pretend 10 minutes have passed.
class FakeCodes:
    def __init__(self):
        self.codes = {}         # email -> {"code_hash", "tries"}
        self.waiting = set()    # emails inside their 60-second wait

    def is_waiting(self, email):
        return email in self.waiting

    def start_wait(self, email):
        self.waiting.add(email)

    def save(self, email, code_hash):
        self.codes[email] = {"code_hash": code_hash, "tries": 0}

    def get(self, email):
        return self.codes.get(email)

    def add_wrong_try(self, email):
        self.codes[email]["tries"] += 1
        return self.codes[email]["tries"]

    def delete(self, email):
        self.codes.pop(email, None)

    def expire(self, email):            # test helper: Redis deleted it after 10 minutes
        self.codes.pop(email, None)


# Remembers who was logged out everywhere
class FakeRefreshTokens:
    def __init__(self):
        self.revoked_for = []

    def revoke_all_for_user(self, user_id):
        self.revoked_for.append(user_id)


# Remembers the emails instead of sending them
class FakeEmailSender:
    def __init__(self):
        self.sent = []

    def send(self, to, subject, text, html):
        self.sent.append({"to": to, "subject": subject, "text": text})


# Builds a service with fakes and one customer sam@example.com (password "OldPassword1!").
# The code is always "123456", so the tests know it.
def make_service(google_only=False):
    users = FakeUserRepository()
    hashed = None if google_only else bcrypt.hashpw(b"OldPassword1!", bcrypt.gensalt()).decode()
    users.add(User(email="sam@example.com", hashed_password=hashed, full_name="Sam", role="customer"))
    codes, tokens, sender = FakeCodes(), FakeRefreshTokens(), FakeEmailSender()
    service = PasswordResetService(users, codes, tokens, sender, make_code=lambda: "123456")
    return service, users, codes, tokens, sender


# Rules 4 + 5: a known email gets a code by email, and only its HASH is stored
def test_code_is_emailed_and_stored_hashed():
    service, _, codes, _, sender = make_service()
    service.request_code("Sam@Example.com")             # any capitals
    assert sender.sent[0]["to"] == "sam@example.com"
    assert "123456" in sender.sent[0]["text"]
    assert codes.get("sam@example.com")["code_hash"] == hash_code("123456")
    assert "123456" not in str(codes.codes)              # never the plain code


# Rule 2: an unknown email: no error, no email (the route shows the same message)
def test_unknown_email_sends_nothing():
    service, _, codes, _, sender = make_service()
    service.request_code("nobody@example.com")
    assert sender.sent == []
    assert codes.get("nobody@example.com") is None


# Rule 3: a Google-only account is told to log in with Google
def test_google_account_is_told_to_use_google():
    service, *_ = make_service(google_only=True)
    with pytest.raises(GoogleAccountError):
        service.request_code("sam@example.com")


# Rule 1: asking again within 60 seconds -> TooSoonError (also for unknown emails)
def test_new_code_needs_60_second_wait():
    service, *_ = make_service()
    service.request_code("sam@example.com")
    with pytest.raises(TooSoonError):
        service.request_code("sam@example.com")
    service.request_code("nobody@example.com")
    with pytest.raises(TooSoonError):
        service.request_code("nobody@example.com")


# Rules 8 + 9 + 10: the correct code changes the password and logs out everywhere
def test_correct_code_changes_password():
    service, users, codes, tokens, _ = make_service()
    service.request_code("sam@example.com")
    service.reset_password("sam@example.com", "123456", NEW_PASSWORD)
    user = users.get_by_email("sam@example.com")
    assert bcrypt.checkpw(NEW_PASSWORD.encode(), user.hashed_password.encode())
    assert tokens.revoked_for == [user.id]
    assert codes.get("sam@example.com") is None          # code deleted


# Rule 7: a wrong code is refused and says how many tries are left
def test_wrong_code_is_refused():
    service, users, *_ = make_service()
    service.request_code("sam@example.com")
    with pytest.raises(CodeError, match="4 tries left"):
        service.reset_password("sam@example.com", "999999", NEW_PASSWORD)
    user = users.get_by_email("sam@example.com")
    assert bcrypt.checkpw(b"OldPassword1!", user.hashed_password.encode())   # unchanged


# Rule 6: an expired code (Redis deleted it after 10 minutes) is refused
def test_expired_code_is_refused():
    service, _, codes, _, _ = make_service()
    service.request_code("sam@example.com")
    codes.expire("sam@example.com")
    with pytest.raises(CodeError, match="expired"):
        service.reset_password("sam@example.com", "123456", NEW_PASSWORD)


# Rule 8: a code works only once
def test_code_works_only_once():
    service, *_ = make_service()
    service.request_code("sam@example.com")
    service.reset_password("sam@example.com", "123456", NEW_PASSWORD)
    with pytest.raises(CodeError, match="expired"):
        service.reset_password("sam@example.com", "123456", "Another1!pass")


# Rule 7: after 5 wrong codes the code is cancelled, even the RIGHT code stops working
def test_five_wrong_codes_cancel_the_code():
    service, *_ = make_service()
    service.request_code("sam@example.com")
    for _ in range(4):
        with pytest.raises(CodeError, match="tries left"):
            service.reset_password("sam@example.com", "999999", NEW_PASSWORD)
    with pytest.raises(CodeError, match="Too many wrong codes"):
        service.reset_password("sam@example.com", "999999", NEW_PASSWORD)
    with pytest.raises(CodeError, match="expired"):
        service.reset_password("sam@example.com", "123456", NEW_PASSWORD)


# Rule 4: a new code replaces the old one (after the 60-second wait)
def test_new_code_replaces_old_one():
    service, _, codes, _, _ = make_service()
    service.request_code("sam@example.com")
    codes.waiting.clear()                                # pretend 60 seconds passed
    service.make_code = lambda: "654321"
    service.request_code("sam@example.com")
    with pytest.raises(CodeError):
        service.reset_password("sam@example.com", "123456", NEW_PASSWORD)
    service.reset_password("sam@example.com", "654321", NEW_PASSWORD)


# --- Through the real routes ---

@pytest.fixture
def client():
    service, *_ = make_service()
    app.dependency_overrides[get_password_reset_service] = lambda: service
    yield TestClient(app)
    app.dependency_overrides.clear()


def csrf():
    return {"X-CSRF-Token": make_csrf_token()}


# Known and unknown emails get exactly the same answer
def test_route_same_answer_for_any_email(client):
    known = client.post("/api/auth/forgot-password", json={"email": "sam@example.com"}, headers=csrf())
    unknown = client.post("/api/auth/forgot-password", json={"email": "x@example.com"}, headers=csrf())
    assert known.status_code == unknown.status_code == 200
    assert known.json() == unknown.json() == {"message": "If that email is registered, we've sent a code."}


# The whole journey through the routes: code -> new password; a weak password gets 422
def test_route_reset_password(client):
    client.post("/api/auth/forgot-password", json={"email": "sam@example.com"}, headers=csrf())
    weak = client.post("/api/auth/reset-password", headers=csrf(),
                       json={"email": "sam@example.com", "code": "123456", "new_password": "weak"})
    assert weak.status_code == 422                       # same password rules as sign up
    wrong = client.post("/api/auth/reset-password", headers=csrf(),
                        json={"email": "sam@example.com", "code": "000000", "new_password": NEW_PASSWORD})
    assert wrong.status_code == 400
    right = client.post("/api/auth/reset-password", headers=csrf(),
                        json={"email": "sam@example.com", "code": "123456", "new_password": NEW_PASSWORD})
    assert right.status_code == 200
    assert right.json()["message"] == "Password changed, please log in."


# The REAL Redis repository: saved hash, tries counter and 10-minute expiry.
# Skipped when Redis is not running (docker compose up -d starts it).
def test_real_redis_repository():
    import redis
    client = redis.Redis(host="localhost", port=6379, decode_responses=True, socket_connect_timeout=1)
    try:
        client.ping()
    except redis.RedisError:
        pytest.skip("Redis is not running")
    repo = ResetCodeRepository(client)
    repo.save("test-redis@example.com", "abc")
    assert repo.get("test-redis@example.com") == {"code_hash": "abc", "tries": 0}
    assert repo.add_wrong_try("test-redis@example.com") == 1
    assert 590 < client.ttl("reset:test-redis@example.com") <= 600    # seconds left
    repo.start_wait("test-redis@example.com")
    assert repo.is_waiting("test-redis@example.com") is True
    repo.delete("test-redis@example.com")
    client.delete("reset-wait:test-redis@example.com")
    assert repo.get("test-redis@example.com") is None
