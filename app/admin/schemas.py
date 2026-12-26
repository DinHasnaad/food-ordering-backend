# admin/schemas.py (#47)
# What the ADMIN sends when rejecting, and what the admin's Pending page gets back.
# NEW (#48): and the platform fee settings (SettingsIn / SettingsOut).

from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.restaurant.schemas import OwnerDishOut, OwnerRestaurantOut


# The reason the owner will see, e.g. "Please list the allergens in the garlic sauce"
class RejectIn(BaseModel):
    reason: str = Field(min_length=3, max_length=255)

    # "   " is not a reason: strip the spaces first, then check again
    @field_validator("reason")
    @classmethod
    def reason_must_have_words(cls, value: str) -> str:
        value = value.strip()
        if len(value) < 3:
            raise ValueError("Please give a short reason the owner can act on")
        return value


# A pending restaurant = everything the owner sees, plus WHO the owner is
class PendingRestaurantOut(OwnerRestaurantOut):
    owner_id: int | None


# A pending dish = everything the owner sees, plus the restaurant's name
class PendingDishOut(OwnerDishOut):
    restaurant_name: str


# GET /api/admin/pending: both lists in one answer
class PendingOut(BaseModel):
    restaurants: list[PendingRestaurantOut]
    dishes: list[PendingDishOut]


# The answer after approve / reject: the new status (and the reason when rejected)
class ReviewOut(BaseModel):
    id: int
    status: str
    rejection_reason: str | None


# ---------- NEW (#48): platform fees ----------
MAX_MARKUP_PERCENT = 50          # #48: the markup must be between 0 and 50%
MAX_FEE_POUNDS = 50              # a sensible top limit, so a typo like 149 is refused


# PUT /api/admin/settings: what the admin sends from the settings form.
# Decimal (not float) = exact money; ge = "greater than or equal", le = "less than or equal".
class SettingsIn(BaseModel):
    service_fee_percent: Decimal = Field(ge=0, le=MAX_MARKUP_PERCENT, decimal_places=2)   # the markup, e.g. 5
    delivery_fee: Decimal = Field(ge=0, le=MAX_FEE_POUNDS, decimal_places=2)              # e.g. 1.49
    surcharge_on: bool                                                                    # True = add it
    surcharge_amount: Decimal = Field(ge=0, le=MAX_FEE_POUNDS, decimal_places=2)          # e.g. 0.50
    surcharge_label: str = Field(min_length=3, max_length=50)                             # e.g. "Rain surcharge"

    # "   " is not a name: strip the spaces, then check again
    @field_validator("surcharge_label")
    @classmethod
    def label_must_have_words(cls, value: str) -> str:
        value = value.strip()
        if len(value) < 3:
            raise ValueError("Please give the surcharge a name, e.g. Rain surcharge")
        return value


# GET / PUT /api/admin/settings: the settings as they are saved now
class SettingsOut(BaseModel):
    # from_attributes = build it straight from the PlatformSettings row
    model_config = ConfigDict(from_attributes=True)

    service_fee_percent: float
    delivery_fee: float
    surcharge_on: bool
    surcharge_amount: float
    surcharge_label: str
