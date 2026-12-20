# restaurant.py (model)
# The restaurants table: one row per restaurant shown on SnackTrack.

from sqlalchemy import (Column, Computed, DateTime, Float, ForeignKey, Index, Integer, Numeric,
                        String, func)
from sqlalchemy.dialects.postgresql import JSONB      # PostgreSQL's JSON column type
from sqlalchemy.dialects.postgresql import TSVECTOR   # NEW (#36): PostgreSQL's search column type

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

    # NEW (#36): the search words of this restaurant, worked out BY POSTGRESQL.
    # to_tsvector('english', ...) splits name + cuisine + description into words and
    # turns each one into its "stem": "Pizzas" -> 'pizza', "Grilled" -> 'grill'.
    # Computed(..., persisted=True) = a GENERATED column: PostgreSQL fills it in itself
    # and updates it whenever the name, cuisine or description changes. We never write to it.
    search_vector = Column(TSVECTOR, Computed(
        "to_tsvector('english', coalesce(name, '') || ' ' || coalesce(cuisine, '') || ' ' "
        "|| coalesce(description, ''))", persisted=True))

    # NEW (#36): a GIN index on the search words. GIN = "Generalised Inverted Index":
    # like the index at the back of a book, it lists each word and the rows that have it,
    # so a search doesn't have to read every row.
    __table_args__ = (
        Index("ix_restaurants_search_vector", "search_vector", postgresql_using="gin"),
    )
