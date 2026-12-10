# test_roles.py
# Tests the role lock (require_role) with pretend users. No database, no token.

import pytest
from fastapi import HTTPException

from app.dependencies import require_role


# Test: a customer calling an admin-only route is refused with 403
def test_customer_is_blocked_from_admin_route():
    check = require_role("admin")                      # build the "admins only" check
    with pytest.raises(HTTPException) as error:
        check({"id": 1, "role": "customer"})           # pretend a customer is calling
    assert error.value.status_code == 403


# Test: an admin calling an admin-only route is let through
def test_admin_is_allowed_on_admin_route():
    check = require_role("admin")
    user = check({"id": 2, "role": "admin"})
    assert user["role"] == "admin"


# Test: a route can allow more than one role (owner OR admin)
def test_owner_is_allowed_when_owner_or_admin():
    check = require_role("restaurant_owner", "admin")
    user = check({"id": 3, "role": "restaurant_owner"})
    assert user["role"] == "restaurant_owner"