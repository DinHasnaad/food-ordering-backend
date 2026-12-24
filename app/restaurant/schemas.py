# restaurant/schemas.py (#44)
# What a restaurant owner SENDS when adding or editing a restaurant, and what we SEND BACK.

import re

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.opening_hours import DAY_KEYS     # ["mon", "tue", ..., "sun"]

HOURS_PATTERN = re.compile(r"^([01]\d|2[0-3]):[0-5]\d-([01]\d|2[0-3]):[0-5]\d$")   # e.g. "11:00-23:00"


class RestaurantIn(BaseModel):
    name: str = Field(min_length=2, max_length=100)
    cuisine: str = Field(min_length=2, max_length=50)          # e.g. "Wraps"
    description: str | None = Field(default=None, max_length=255)
    address_line: str = Field(min_length=3, max_length=200)
    postcode: str = Field(min_length=5, max_length=8)
    # e.g. {"mon": "11:00-22:00", "sat": "12:00-23:00"}. A day that is missing = closed.
    opening_hours: dict[str, str]
    # How far it delivers. Small on purpose: SnackTrack promises food in about 20 minutes.
    delivery_radius_miles: float = Field(gt=0, le=10)

    # Every key must be a day name and every value must look like "HH:MM-HH:MM"
    @field_validator("opening_hours")
    @classmethod
    def hours_must_be_valid(cls, value: dict[str, str]) -> dict[str, str]:
        if not value:
            raise ValueError("Open on at least one day")
        for day, hours in value.items():
            if day not in DAY_KEYS:
                raise ValueError(f"Unknown day: {day} (use mon, tue, wed, thu, fri, sat, sun)")
            if not HOURS_PATTERN.match(hours):
                raise ValueError(f"Hours for {day} must look like 11:00-22:00")
        return value


# What the owner sees about each of their restaurants, including its status
class OwnerRestaurantOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)    # read a Restaurant object directly

    id: int
    name: str
    cuisine: str
    description: str | None
    address_line: str
    postcode: str
    opening_hours: dict[str, str]
    delivery_radius_miles: float
    status: str                         # pending / approved / rejected
    rejection_reason: str | None        # the admin's reason, only when rejected
