# admin/schemas.py (#47)
# What the ADMIN sends when rejecting, and what the admin's Pending page gets back.

from pydantic import BaseModel, Field, field_validator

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
