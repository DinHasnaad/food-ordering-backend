# restaurant.py (model)
# The restaurants table: one row per restaurant shown on SnackTrack.

from sqlalchemy import Column, DateTime, Float, ForeignKey, Integer, Numeric, String, func
from sqlalchemy.dialects.postgresql import JSONB      # PostgreSQL's JSON column type

from app.database import Base


class Restaurant(Base):
    __tablename__ = "restaurants"

    id = Column(Integer, primary_key=True)
    name = Column(String(100), nullable=False)                 # e.g. "Wrap Rapid"
    cuisine = Column(String(50), nullable=False)               # e.g. "Wraps"
    description = Column(String(255), nullable=True)
    address_line = Column(String(200), nullable=False)
    postcode = Column(String(8), nullable=False)
    # Where the restaurant is, so we can work out the distance to the customer (#17)
    latitude = Column(Float, nullable=False)
    longitude = Column(Float, nullable=False)
    delivery_radius_miles = Column(Float, nullable=False, server_default="3")
    delivery_fee = Column(Numeric(6, 2), nullable=False, server_default="1.49")   # pounds
    # Opening hours per day (#28), e.g. {"mon": "11:00-22:00", "sun": "12:00-21:00"}
    opening_hours = Column(JSONB, nullable=False)
    photo_url = Column(String(500), nullable=True)             # empty = show a placeholder
    # Who owns it (Epic 4). Empty for our sample restaurants.
    owner_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
