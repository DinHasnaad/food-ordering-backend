# user.py (schemas)
# Pydantic classes = the shape of the JSON the API accepts and returns.
# FastAPI checks incoming JSON against these BEFORE our code runs.
import re                                # "regular expressions": search text for patterns
from pydantic import field_validator     # lets us add our own check to one field
from pydantic import BaseModel, ConfigDict, EmailStr, Field


# Data the browser SENDS when someone signs up
class UserCreate(BaseModel):
    email: EmailStr                                      # must look like a real email
    password: str = Field(min_length=8)                  # at least 8 characters
    full_name: str = Field(min_length=1, max_length=100)
    phone: str | None = Field(default=None, pattern=r"^07\d{9}$")  # optional UK mobile: 07 + 9 digits
    
    # Extra check on the password, run by Pydantic BEFORE our route code.
    # Each re.search looks for at least one character of that kind.
    @field_validator("password")
    @classmethod
    def password_must_be_strong(cls, value: str) -> str:
        if not re.search(r"[A-Z]", value):          # A to Z
            raise ValueError("Password needs an upper case letter")
        if not re.search(r"[a-z]", value):          # a to z
            raise ValueError("Password needs a lower case letter")
        if not re.search(r"[0-9]", value):          # 0 to 9
            raise ValueError("Password needs a number")
        if not re.search(r"[^A-Za-z0-9]", value):   # ^ means "NOT": anything not a letter or number
            raise ValueError("Password needs a special character, e.g. ! or @")
        return value                                # all checks passed: keep the password


# Data we SEND BACK about a user (no password, ever)
class UserOut(BaseModel):
    # from_attributes=True lets Pydantic read a SQLAlchemy User object directly
    model_config = ConfigDict(from_attributes=True)

    id: int
    email: EmailStr
    full_name: str
    phone: str | None
    role: str  # "customer", "restaurant_owner" or "admin"
    address_line: str | None = None   # None until the customer fills it in
    city: str | None = None
    postcode: str | None = None

# NEW (#13): forgot password, step 1: the browser sends only the email
class ForgotPasswordRequest(BaseModel):
    email: EmailStr


# NEW (#13): forgot password, step 2: email + the 6-digit code + the new password
class ResetPasswordRequest(BaseModel):
    email: EmailStr
    code: str = Field(pattern=r"^\d{6}$")          # exactly 6 digits
    new_password: str = Field(min_length=8)

    # Same password rules as sign up: reuse UserCreate's check instead of copying it
    @field_validator("new_password")
    @classmethod
    def password_must_be_strong(cls, value: str) -> str:
        return UserCreate.password_must_be_strong(value)


# NEW (#13): a short message for the page to show
class MessageOut(BaseModel):
    message: str


    # What we SEND BACK after a successful log in
class Token(BaseModel):
    access_token: str              # the JWT itself
    token_type: str = "bearer"     # standard name: "send it as 'Bearer <token>'"
    refresh_token: str | None = None   # 7-day token used to get a new access token (#8)

# Data the browser SENDS when the customer presses Save on the Profile page.
# There is NO email field: email is the login, so it can't be changed here.
# If someone sends "email" anyway, Pydantic simply ignores it.
class UserUpdate(BaseModel):
    full_name: str = Field(min_length=2, max_length=100)                 # same rule as #9 says
    phone: str | None = Field(default=None, pattern=r"^07\d{9}$")        # UK mobile, same as sign up
    address_line: str | None = Field(default=None, max_length=200)
    city: str | None = Field(default=None, max_length=100)
    postcode: str | None = Field(default=None, max_length=8)

# Data the browser SENDS after the customer clicks "Sign in with Google".
# "code" is the ID token Google gave the browser.
class GoogleLogin(BaseModel):
    code: str

# Data the browser SENDS to /api/auth/refresh and /api/auth/logout
class RefreshRequest(BaseModel):
    refresh_token: str