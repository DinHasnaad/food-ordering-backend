# allergen.py (model)
# Allergens (#55): the "allergens" table holds the 14 allergens UK food businesses
# must declare, and "menu_item_allergens" links dishes to allergens.
#
# This is a MANY-TO-MANY relationship:
#   one dish can contain many allergens (a cookie: gluten, milk, eggs, soya)
#   one allergen is in many dishes (milk: nachos, toasties, cookie...)
# so we need a "link table" in the middle with one row per (dish, allergen) pair.

from sqlalchemy import Column, ForeignKey, Integer, String, Table

from app.database import Base

# The LINK TABLE. It has no model class of its own: it only holds pairs of ids.
# Both columns together are the primary key, so the same pair can't be added twice.
menu_item_allergens = Table(
    "menu_item_allergens",
    Base.metadata,
    Column("menu_item_id", Integer, ForeignKey("menu_items.id", ondelete="CASCADE"), primary_key=True),
    Column("allergen_id", Integer, ForeignKey("allergens.id", ondelete="CASCADE"), primary_key=True),
)


class Allergen(Base):
    __tablename__ = "allergens"

    id = Column(Integer, primary_key=True)
    name = Column(String(30), nullable=False, unique=True)   # e.g. "milk" (unique: no duplicates)


# The 14 UK allergens (seeded by the Alembic data migration)
UK_ALLERGENS = ("celery", "cereals containing gluten", "crustaceans", "eggs", "fish", "lupin", "milk",
                "molluscs", "mustard", "peanuts", "sesame", "soya", "sulphites", "tree nuts")
