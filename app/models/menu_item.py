# menu_item.py (model)
# The menu_items table: one row per dish or drink, linked to a restaurant.

from sqlalchemy import Boolean, Column, ForeignKey, Integer, Numeric, String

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


# The only values allowed in the text columns above
SECTIONS = ("Starters", "Mains", "Desserts", "Drinks")
DIET_TYPES = ("vegetarian", "vegan", "non_veg")
HALAL_STATUSES = ("halal", "non_halal", "not_applicable")
