# restaurant/schemas.py (#44, #45, #46)
# What a restaurant owner SENDS when adding or editing a restaurant or a dish, and what we SEND BACK.

import re
from datetime import datetime     # NEW (owner orders)
from decimal import Decimal          # NEW (#45): exact money, like the Numeric price column

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.opening_hours import DAY_KEYS     # ["mon", "tue", ..., "sun"]
from app.models.allergen import UK_ALLERGENS                              # NEW (#45): the 14 names
from app.models.menu_item import DIET_TYPES, HALAL_STATUSES, SECTIONS     # NEW (#45): allowed values
from app.models.menu_item import DISH_EMOJIS                              # NEW (#46): the emoji list
from app.photo_storage import MAX_PHOTO_BYTES, PHOTO_TYPES, restaurant_photo_url   # NEW (#46)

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
    photo_url: str | None = None        # NEW (#46): a short-lived link to the photo (None = no photo)

    # NEW (#46): build it from a Restaurant, with photo_url = a fresh pre-signed S3 link
    # (the photo_url COLUMN only holds old sample links; the owner's photo is photo_key).
    # classmethod = called on the class itself: OwnerRestaurantOut.of(restaurant)
    @classmethod
    def of(cls, restaurant):
        out = cls.model_validate(restaurant)
        out.photo_url = restaurant_photo_url(restaurant)
        return out


# ---------- NEW (#45): dishes ----------

MAX_PREP_MINUTES = 10    # SnackTrack rule: about 20 minutes to the door, so a dish takes 10 or less


# What the owner sends when adding or editing a dish
class DishIn(BaseModel):
    name: str = Field(min_length=2, max_length=100)
    description: str | None = Field(default=None, max_length=255)
    section: str                                   # Starters, Mains, Desserts or Drinks
    # gt=0: the price must be MORE than 0. max_digits=6, decimal_places=2 = fits Numeric(6, 2)
    price: Decimal = Field(gt=0, max_digits=6, decimal_places=2)
    diet_type: str                                 # vegetarian, vegan or non_veg
    halal_status: str                              # halal, non_halal or not_applicable
    prep_minutes: int = Field(ge=1, le=MAX_PREP_MINUTES)   # feeds the delivery countdown
    is_available: bool = True                      # False = shown as "Sold out"
    allergens: list[str] = []                      # ticked from the 14 UK allergens, e.g. ["milk"]
    emoji: str | None = None                       # NEW (#46): the dish picture, from DISH_EMOJIS

    # Each text choice must be one of the allowed values (a typo would break the menu filters)
    @field_validator("section")
    @classmethod
    def section_must_be_known(cls, value: str) -> str:
        if value not in SECTIONS:
            raise ValueError(f"Section must be one of: {', '.join(SECTIONS)}")
        return value

    @field_validator("diet_type")
    @classmethod
    def diet_must_be_known(cls, value: str) -> str:
        if value not in DIET_TYPES:
            raise ValueError(f"Diet must be one of: {', '.join(DIET_TYPES)}")
        return value

    @field_validator("halal_status")
    @classmethod
    def halal_must_be_known(cls, value: str) -> str:
        if value not in HALAL_STATUSES:
            raise ValueError(f"Halal must be one of: {', '.join(HALAL_STATUSES)}")
        return value

    # NEW (#46): only an emoji from the list, so every menu keeps the SnackTrack look
    @field_validator("emoji")
    @classmethod
    def emoji_must_be_from_list(cls, value: str | None) -> str | None:
        if value is not None and value not in DISH_EMOJIS:
            raise ValueError("Please pick an emoji from the list")
        return value

    # Every allergen must be one of the 14 UK allergens. sorted(set(...)) drops a name ticked twice.
    @field_validator("allergens")
    @classmethod
    def allergens_must_be_known(cls, value: list[str]) -> list[str]:
        for name in value:
            if name not in UK_ALLERGENS:
                raise ValueError(f"Unknown allergen: {name}")
        return sorted(set(value))


# Sold out / back in stock: the ONLY field the owner can change without the admin checking again
class AvailabilityIn(BaseModel):
    is_available: bool


# What the owner sees about each dish, including its status
class OwnerDishOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)    # read a MenuItem object directly

    id: int
    restaurant_id: int
    name: str
    description: str | None
    section: str
    price: float                       # Numeric in the database, sent as a normal number e.g. 8.5
    diet_type: str
    halal_status: str
    prep_minutes: int
    is_available: bool
    allergens: list[str]               # e.g. ["eggs", "milk"]
    emoji: str | None = None           # NEW (#46): the chosen emoji (None = guessed from the name)
    status: str                        # pending / approved / rejected
    rejection_reason: str | None       # the admin's reason, only when rejected

    # The model holds Allergen rows; the owner only needs their names
    @field_validator("allergens", mode="before")
    @classmethod
    def allergen_names(cls, value):
        return [a if isinstance(a, str) else a.name for a in value]


# ---------- NEW (#46): the restaurant photo ----------

# Step 1: the owner's browser says what it wants to upload, e.g. {"content_type": "image/png", "size_bytes": 81234}
class PhotoUploadIn(BaseModel):
    content_type: str
    size_bytes: int = Field(gt=0, le=MAX_PHOTO_BYTES)    # 5 MB at most

    @field_validator("content_type")
    @classmethod
    def must_be_jpg_or_png(cls, value: str) -> str:
        if value not in PHOTO_TYPES:
            raise ValueError("Only JPG or PNG photos")
        return value


# The pre-signed upload: the browser POSTs "fields" + the file to "url" (straight to S3),
# then tells us the "key" (step 2)
class PhotoUploadOut(BaseModel):
    url: str
    fields: dict[str, str]
    key: str


# Step 2: "the upload worked, use this photo": {"key": "restaurants/12/3f9a...jpg"}
class PhotoSaveIn(BaseModel):
    key: str = Field(max_length=300)


# NEW (owner orders): one dish line on an order, as the kitchen needs it
class OwnerOrderItemOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    name: str
    size_name: str | None
    quantity: int
    prep_minutes: int


# NEW (owner orders): one order on the owner's Orders tab.
# No customer name, address or phone: the kitchen doesn't need them (only the rider would),
# so only the postcode AREA is shown (Rule 17).
class OwnerOrderOut(BaseModel):
    id: int
    order_number: str                 # e.g. "ST-10030"
    restaurant_id: int
    restaurant_name: str
    status: str                       # paid / preparing / out_for_delivery / delivered / cancelled
    paid_at: datetime
    ready_at: datetime | None         # when the food should be ready for the rider
    pickup_at: datetime | None        # when the rider collects it
    cancelled_at: datetime | None
    items_subtotal: Decimal           # the food total (before SnackTrack's fees)
    delivery_area: str                # e.g. "IG1" (first half of the postcode only)
    items: list[OwnerOrderItemOut]


# NEW (owner orders): GET /api/owner/orders -> today's orders + the backend's clock
# (the page uses server_time for "ready in 4 min", like the customer countdown)
class OwnerOrdersOut(BaseModel):
    server_time: datetime
    orders: list[OwnerOrderOut]
