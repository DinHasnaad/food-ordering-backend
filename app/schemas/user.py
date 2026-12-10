# user.py (schemas)
# Pydantic classes = the shape of the JSON the API accepts and returns.
# FastAPI checks incoming JSON against these BEFORE our code runs.

from pydantic import BaseModel, ConfigDict, EmailStr, Field


# Data the browser SENDS when someone signs up
class UserCreate(BaseModel):
    email: EmailStr                                      # must look like a real email
    password: str = Field(min_length=8)                  # at least 8 characters
    full_name: str = Field(min_length=1, max_length=100)
    phone: str | None = Field(default=None, pattern=r"^07\d{9}$")  # optional UK mobile: 07 + 9 digits


# Data we SEND BACK about a user (no password, ever)
class UserOut(BaseModel):
    # from_attributes=True lets Pydantic read a SQLAlchemy User object directly
    model_config = ConfigDict(from_attributes=True)

    id: int
    email: EmailStr
    full_name: str
    phone: str | None
    role: str  # "customer", "restaurant_owner" or "admin"