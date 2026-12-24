# user_service.py
# The service holds the business RULES for users.
# It never writes SQL; it asks the repository to read and save.

import bcrypt                              # library that hashes passwords

from app.models.user import User
from app.schemas.user import UserCreate
from app.security import create_access_token, verify_password
from app.schemas.user import UserUpdate


# Our own error type, so the route can turn it into a 400 message
class EmailAlreadyUsedError(Exception):
    pass

# Raised when the email OR password is wrong (we never say which one)
class WrongLoginError(Exception):
    pass

# Raised when the user id from the token no longer exists (e.g. account deleted)
class UserNotFoundError(Exception):
    pass

class UserService:
    # The service is GIVEN a repository (real one in the app, fake one in tests)
    def __init__(self, repo):
        self.repo = repo

    # Sign up a new customer
    # NEW (#44): role = "customer" (normal sign up) or "restaurant_owner" ("Become a partner").
    # The ROUTE chooses it, never the browser, so nobody can sign up as an admin.
    def sign_up(self, data: UserCreate, role: str = "customer") -> User:
        email = data.email.lower()  # store emails in lower case so "Sam@x.com" = "sam@x.com"

        # RULE 1: an email can only be registered once
        if self.repo.get_by_email(email) is not None:
            raise EmailAlreadyUsedError("Email already used")

        # RULE 2: never store the real password, only a hash of it
        hashed = bcrypt.hashpw(data.password.encode(), bcrypt.gensalt()).decode()

        # Build the User row and ask the repository to save it
        user = User(
            email=email,
            hashed_password=hashed,
            full_name=data.full_name,
            phone=data.phone,
            role=role,  # chosen by the route (customer or restaurant_owner), never by the request
        )
        return self.repo.add(user)

        # Log in: check the email and password, then return a JWT access token
    def log_in(self, email: str, password: str) -> str:
        user = self.repo.get_by_email(email.lower())   # emails are saved in lower case

        # RULE: one message for every failure, so an attacker can't tell
        # whether the email exists or only the password was wrong.
        #   user is None                 -> no account with this email
        #   user.hashed_password is None -> account made with Google (no password)
        #   verify_password(...) False   -> wrong password
        if user is None or user.hashed_password is None or not verify_password(password, user.hashed_password):
            raise WrongLoginError("Wrong email or password")

        # Everything is correct: make a token holding the user's id and role
        return create_access_token(user.id, user.role)

        # View profile: find the user by the id that came from their token
    def get_profile(self, user_id: int) -> User:
        user = self.repo.get_by_id(user_id)
        if user is None:
            raise UserNotFoundError("User not found")
        return user

    # Edit profile: change name, phone and address. Email is never changed here.
    def update_profile(self, user_id: int, data: UserUpdate) -> User:
        user = self.get_profile(user_id)          # reuse the method above (raises if missing)

        user.full_name = data.full_name
        user.phone = data.phone
        user.address_line = data.address_line
        user.city = data.city
        # Save postcodes in capitals so "e1 6an" and "E1 6AN" are the same
        user.postcode = data.postcode.upper() if data.postcode else None

        return self.repo.update(user)             # repository saves the changes

    # Google log in. google_info = the details from a CHECKED Google token
    # (email, name, sub). Returns our own JWT access token, the same as log_in.
    def google_log_in(self, google_info: dict) -> str:
        email = google_info["email"].lower()
        user = self.repo.get_by_email(email)

        if user is None:
            # RULE 1: first time with Google -> create a customer account with NO password
            user = User(
                email=email,
                hashed_password=None,              # Google users don't have a password here
                full_name=google_info.get("name", email),
                google_id=google_info["sub"],      # Google's id for this person
                role="customer",
            )
            user = self.repo.add(user)
        elif user.google_id is None:
            # RULE 2: this email already signed up normally -> link Google to the SAME account
            user.google_id = google_info["sub"]
            user = self.repo.update(user)
        # RULE 3: returning Google user -> nothing to change, just log them in

        return create_access_token(user.id, user.role)