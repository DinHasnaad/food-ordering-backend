# test_user_service.py
# Tests the UserService RULES using a FAKE repository.
# No PostgreSQL is used: users are kept in a normal Python list.

import bcrypt
import pytest
import jwt                                                  # to open the token and look inside
from app.config import settings                             # secret key needed to open it
from app.services.user_service import WrongLoginError
from pydantic import ValidationError   # the error Pydantic raises when data breaks a rule
from app.schemas.user import UserUpdate

from app.schemas.user import UserCreate
from app.services.user_service import EmailAlreadyUsedError, UserService


# A fake repository with the same method names the service uses
# (get_by_email and add), but it stores users in a list instead of a table.
class FakeUserRepository:
    def __init__(self):
        self.users = []          # our pretend "users" table

    # Look through the list for a matching email
    def get_by_email(self, email):
        for user in self.users:
            if user.email == email:
                return user
        return None

    # "Save" the user: give it an id and add it to the list
    def add(self, user):
        user.id = len(self.users) + 1
        self.users.append(user)
        return user

        # Find a user in the list by id
    def get_by_id(self, item_id):
        for user in self.users:
            if user.id == item_id:
                return user
        return None

    # "Save" changes: the object in the list was already changed, so just return it
    def update(self, user):
        return user


# Helper method: builds sign up data so each test doesn't repeat it
def make_sign_up(email="Sam@Example.com"):
    return UserCreate(email=email, password="Password123!", full_name="Sam Taylor", phone="07700900123")


# Test 1: a new user is saved, and the email is stored in lower case
def test_sign_up_saves_new_user():
    repo = FakeUserRepository()
    service = UserService(repo)            # give the service the FAKE repository
    user = service.sign_up(make_sign_up())
    assert user.id == 1
    assert len(repo.users) == 1
    assert user.email == "sam@example.com"


# Test 2: the real password is never stored, only a hash that matches it
def test_password_is_hashed_not_stored_as_plain_text():
    service = UserService(FakeUserRepository())
    user = service.sign_up(make_sign_up())
    assert user.hashed_password != "Password123!"
    assert bcrypt.checkpw(b"Password123!", user.hashed_password.encode())


# Test 3: signing up twice with the same email raises our error and saves nothing new
def test_same_email_twice_is_rejected():
    repo = FakeUserRepository()
    service = UserService(repo)
    service.sign_up(make_sign_up())
    with pytest.raises(EmailAlreadyUsedError):
        service.sign_up(make_sign_up(email="sam@example.com"))
    assert len(repo.users) == 1

# Test 4: every new sign up gets the "customer" role
def test_new_sign_up_is_a_customer():
    service = UserService(FakeUserRepository())
    user = service.sign_up(make_sign_up())
    assert user.role == "customer"


# Test 5: someone can't make themselves admin by sending "role": "admin".
# UserCreate has no role field, so Pydantic ignores it.
def test_cannot_choose_own_role_at_sign_up():
    service = UserService(FakeUserRepository())
    data = UserCreate(email="sneaky@example.com", password="Password123!",
                      full_name="Sneaky", role="admin")
    user = service.sign_up(data)
    assert user.role == "customer"

# Test 6: a weak password (no capital letter, no special character) is refused
# before it ever reaches the service
def test_weak_password_is_rejected():
    with pytest.raises(ValidationError):
        UserCreate(email="sam@example.com", password="password123", full_name="Sam Taylor")

# Test 7: correct email and password -> a token holding the user's id and role
def test_log_in_with_correct_password_gives_token():
    service = UserService(FakeUserRepository())
    service.sign_up(make_sign_up())                          # Sam signs up first
    token = service.log_in("sam@example.com", "Password123!")
    # Open the token with our secret key and check what's inside
    payload = jwt.decode(token, settings.jwt_secret_key, algorithms=[settings.jwt_algorithm])
    assert payload["sub"] == "1"
    assert payload["role"] == "customer"

# Test 8: right email, wrong password -> WrongLoginError
def test_log_in_with_wrong_password_fails():
    service = UserService(FakeUserRepository())
    service.sign_up(make_sign_up())
    with pytest.raises(WrongLoginError):
        service.log_in("sam@example.com", "WrongPassword1!")


# Test 9: email nobody signed up with -> the SAME WrongLoginError
def test_log_in_with_unknown_email_fails():
    service = UserService(FakeUserRepository())
    with pytest.raises(WrongLoginError):
        service.log_in("nobody@example.com", "Password123!")


# Test 10: a customer can view their own profile
def test_view_profile():
    service = UserService(FakeUserRepository())
    service.sign_up(make_sign_up())
    user = service.get_profile(1)
    assert user.email == "sam@example.com"


# Test 11: a good update changes name, phone and address, but never the email
def test_update_profile():
    service = UserService(FakeUserRepository())
    service.sign_up(make_sign_up())
    data = UserUpdate(full_name="Sam T", phone="07700900999",
                      address_line="Flat 3, 18 Example Street", city="London", postcode="e1 6an")
    user = service.update_profile(1, data)
    assert user.full_name == "Sam T"
    assert user.postcode == "E1 6AN"              # saved in capitals
    assert user.email == "sam@example.com"        # unchanged


# Test 12: a bad phone number is refused by the UserUpdate rules
def test_update_profile_with_bad_phone_is_rejected():
    with pytest.raises(ValidationError):
        UserUpdate(full_name="Sam Taylor", phone="123")