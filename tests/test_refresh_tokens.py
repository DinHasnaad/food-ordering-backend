# test_refresh_tokens.py
# Tests the refresh token RULES (#8) with FAKE repositories (no database).

from datetime import datetime, timedelta, timezone

import pytest

from app.models.user import User
from app.services.token_service import InvalidRefreshTokenError, TokenService, hash_token
from tests.test_user_service import FakeUserRepository     # reuse the fake users list


# A fake refresh_tokens table: a normal Python list
class FakeRefreshTokenRepository:
    def __init__(self):
        self.rows = []

    def add(self, row):
        row.id = len(self.rows) + 1
        self.rows.append(row)
        return row

    def update(self, row):
        return row                      # the row in the list was already changed

    def get_by_hash(self, token_hash):
        for row in self.rows:
            if row.token_hash == token_hash:
                return row
        return None


# Helper: a TokenService with one customer (id 1) already saved
def make_service():
    users = FakeUserRepository()
    users.add(User(email="sam@example.com", full_name="Sam Taylor", role="customer"))
    tokens = FakeRefreshTokenRepository()
    return TokenService(tokens, users), tokens


# Test: a new refresh token is saved as a HASH, lasts about 7 days, and is not revoked
def test_create_refresh_token_saves_hash_only():
    service, tokens = make_service()
    token = service.create_refresh_token(1)
    row = tokens.rows[0]
    assert row.token_hash == hash_token(token)
    assert row.token_hash != token                     # the real token is never stored
    assert row.revoked is False
    assert row.expires_at > datetime.now(timezone.utc) + timedelta(days=6)


# Test: refresh gives a new pair, and the OLD refresh token stops working (rotation)
def test_refresh_rotates_the_token():
    service, tokens = make_service()
    old = service.create_refresh_token(1)

    access, new = service.refresh(old)

    assert access != ""
    assert new != old
    assert tokens.rows[0].revoked is True              # old one cancelled
    with pytest.raises(InvalidRefreshTokenError):
        service.refresh(old)                           # using the old one again fails


# Test: an expired refresh token is refused
def test_expired_refresh_token_is_refused():
    service, tokens = make_service()
    token = service.create_refresh_token(1)
    tokens.rows[0].expires_at = datetime.now(timezone.utc) - timedelta(minutes=1)   # pretend it's 8 days later
    with pytest.raises(InvalidRefreshTokenError):
        service.refresh(token)


# Test: an unknown (made-up) refresh token is refused
def test_unknown_refresh_token_is_refused():
    service, _ = make_service()
    with pytest.raises(InvalidRefreshTokenError):
        service.refresh("made-up-token")


# Test: after log out, the refresh token is revoked and can't be used
def test_log_out_revokes_the_token():
    service, tokens = make_service()
    token = service.create_refresh_token(1)

    service.log_out(token)

    assert tokens.rows[0].revoked is True
    with pytest.raises(InvalidRefreshTokenError):
        service.refresh(token)
