# user_service.py
# The service holds the business RULES for users.
# It never writes SQL; it asks the repository to read and save.

import bcrypt                              # library that hashes passwords

from app.models.user import User
from app.schemas.user import UserCreate


# Our own error type, so the route can turn it into a 400 message
class EmailAlreadyUsedError(Exception):
    pass


class UserService:
    # The service is GIVEN a repository (real one in the app, fake one in tests)
    def __init__(self, repo):
        self.repo = repo

    # Sign up a new customer
    def sign_up(self, data: UserCreate) -> User:
        email = data.email.lower()  # store emails in lower case so "Sam@x.com" = "sam@x.com"

        # RULE 1: an email can only be registered once
        if self.repo.get_by_email(email) is not None:
            raise EmailAlreadyUsedError("This email is already registered")

        # RULE 2: never store the real password, only a hash of it
        hashed = bcrypt.hashpw(data.password.encode(), bcrypt.gensalt()).decode()

        # Build the User row and ask the repository to save it
        user = User(
            email=email,
            hashed_password=hashed,
            full_name=data.full_name,
            phone=data.phone,
            role="customer",  # every sign up is a customer; never taken from the request
        )
        return self.repo.add(user)