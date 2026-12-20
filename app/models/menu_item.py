# menu_item.py (model)
# The menu_items table: one row per dish or drink, linked to a restaurant.

from sqlalchemy import Boolean, Column, Computed, ForeignKey, Index, Integer, Numeric, String
from sqlalchemy.dialects.postgresql import TSVECTOR   # NEW (#36): PostgreSQL's search column type
from sqlalchemy.orm import relationship   # NEW (#53, #55): lets Python follow links to other tables

from app.models.allergen import menu_item_allergens   # NEW (#55): the link table

from app.database import Base


class MenuItem(Base):
    __tablename__ = "menu_items"

    id = Column(Integer, primary_key=True)
    # Which restaurant sells it (links to restaurants.id)
    restaurant_id = Column(Integer, ForeignKey("restaurants.id"), nullable=False, index=True)
    name = Column(String(100), nullable=False)                 # e.g. "Chicken Shawarma Wrap"
    description = Column(String(255), nullable=True)
    section = Column(String(20), nullable=False)               # "Starters", "Mains", "Desserts" or "Drinks"
    price = Column(Numeric(6, 2), nullable=False)              # pounds, e.g. 5.49 (Numeric = exact money)
    photo_url = Column(String(500), nullable=True)             # empty = show a placeholder
    diet_type = Column(String(12), nullable=False)             # "vegetarian", "vegan" or "non_veg"
    halal_status = Column(String(14), nullable=False)          # "halal", "non_halal" or "not_applicable"
    prep_minutes = Column(Integer, nullable=False)             # SnackTrack rule: 10 or less (feeds the countdown)
    is_available = Column(Boolean, nullable=False, server_default="true")   # False = greyed out

    # NEW (#53): dish.sizes = a list of this dish's MenuItemSize rows, cheapest first.
    # relationship() is NOT a column: SQLAlchemy fills it by following menu_item_sizes.menu_item_id.
    sizes = relationship("MenuItemSize", order_by="MenuItemSize.price")
    # NEW (#55): dish.allergens = a list of Allergen rows, found THROUGH the link table
    # (secondary=...). This is how SQLAlchemy does many-to-many.
    allergens = relationship("Allergen", secondary=menu_item_allergens, order_by="Allergen.name")

    # NEW (#36): the search words of this dish (name + description), made by PostgreSQL,
    # the same way as Restaurant.search_vector, with its own GIN index
    search_vector = Column(TSVECTOR, Computed(
        "to_tsvector('english', coalesce(name, '') || ' ' || coalesce(description, ''))",
        persisted=True))

    __table_args__ = (
        Index("ix_menu_items_search_vector", "search_vector", postgresql_using="gin"),
    )


# The only values allowed in the text columns above
SECTIONS = ("Starters", "Mains", "Desserts", "Drinks")
DIET_TYPES = ("vegetarian", "vegan", "non_veg")
HALAL_STATUSES = ("halal", "non_halal", "not_applicable")
