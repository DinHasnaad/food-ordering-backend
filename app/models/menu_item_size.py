# menu_item_size.py (model)
# The menu_item_sizes table (#53): one row per SIZE of a dish, with its own price.
# One dish can have many sizes (one-to-many), e.g.
#   Berry Blast Smoothie -> Small £3.99, Medium £4.79, Large £5.49
# A dish with NO rows here has only one size, so menu_items.price is its price.

from sqlalchemy import Column, ForeignKey, Integer, Numeric, String

from app.database import Base


class MenuItemSize(Base):
    __tablename__ = "menu_item_sizes"

    id = Column(Integer, primary_key=True)
    # Which dish this size belongs to (links to menu_items.id).
    # ondelete="CASCADE": if the dish is deleted, its sizes are deleted too.
    menu_item_id = Column(Integer, ForeignKey("menu_items.id", ondelete="CASCADE"),
                          nullable=False, index=True)
    name = Column(String(20), nullable=False)          # "Small", "Regular", "Large"...
    price = Column(Numeric(6, 2), nullable=False)      # pounds, e.g. 4.79
