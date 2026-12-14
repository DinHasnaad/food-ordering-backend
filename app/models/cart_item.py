# cart_item.py (model)
# The cart_items table (#15): one row per LINE in a customer's cart.
# A line = one dish (and one size, if the dish has sizes) with a quantity.
# The cart is saved in the database, so it is still there after logging out and in.
# There is no separate "carts" table: a customer's cart = all their cart_items rows.

from sqlalchemy import Column, ForeignKey, Integer
from sqlalchemy.orm import relationship

from app.database import Base


class CartItem(Base):
    __tablename__ = "cart_items"

    id = Column(Integer, primary_key=True)
    # Whose cart this line is in (links to users.id).
    # ondelete="CASCADE": if the user is deleted, their cart lines go too.
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"),
                     nullable=False, index=True)
    # Which dish (links to menu_items.id)
    menu_item_id = Column(Integer, ForeignKey("menu_items.id", ondelete="CASCADE"),
                          nullable=False)
    # Which size (#53). Empty (NULL) for a dish that has no sizes.
    size_id = Column(Integer, ForeignKey("menu_item_sizes.id", ondelete="CASCADE"),
                     nullable=True)
    quantity = Column(Integer, nullable=False)    # 1 to 20

    # relationship(): not columns. They let Python follow the links,
    # e.g. line.menu_item.name or line.size.price
    menu_item = relationship("MenuItem")
    size = relationship("MenuItemSize")


# The most of one line a customer can order (stops typos like 200 wraps)
MAX_QUANTITY = 20
