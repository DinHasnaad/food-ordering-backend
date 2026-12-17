# rating.py (schemas) (#38)
# What the browser sends when rating an order, and what it gets back.

from datetime import datetime

from pydantic import BaseModel, Field, field_validator

from app.models.rating import RATING_TAGS


# POST /api/orders/{id}/rating  e.g. {"stars": 5, "tags": ["fast"], "comment": "Still hot!"}
class RatingIn(BaseModel):
    # Field(ge=1, le=5): 0 or 6 stars is refused with a 422 before our code even runs
    stars: int = Field(ge=1, le=5)
    tags: list[str] = []
    comment: str | None = Field(default=None, max_length=500)

    # Only the 5 chips on the card are allowed
    @field_validator("tags")
    @classmethod
    def known_tags(cls, tags: list[str]) -> list[str]:
        unknown = [tag for tag in tags if tag not in RATING_TAGS]
        if unknown:
            raise ValueError(f"Unknown tag: {', '.join(unknown)}")
        return list(dict.fromkeys(tags))       # drops repeats, keeps the order

    # An empty or blank review is saved as "no review"
    @field_validator("comment")
    @classmethod
    def blank_is_none(cls, comment: str | None) -> str | None:
        return comment.strip() or None if comment else None


# One saved rating (my rating on the order page)
class RatingOut(BaseModel):
    order_id: int
    stars: int
    tags: list[str]
    comment: str | None
    created_at: datetime


# GET /api/restaurants/{id}/ratings -> the "Wrap Rapid ratings" box (screenshot 08)
class RestaurantRatings(BaseModel):
    restaurant_id: int
    average: float | None        # e.g. 4.6; None = no ratings yet ("New")
    count: int                   # e.g. 212
    by_stars: dict[int, int]     # {5: 150, 4: 40, 3: 12, 2: 6, 1: 4}, every key 1-5 present
