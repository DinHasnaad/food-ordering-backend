# cart_repository.py
# The ONLY place that reads or writes the "cart_items" table.
# It follows the BaseRepository contract (the 5 methods) and adds
# get_lines (one customer's cart) and clear (empty one customer's cart).

from sqlalchemy import delete, select
from sqlalchemy.orm import Session, selectinload

from app.models.cart_item import CartItem
from app.repositories.base import BaseRepository


class CartRepository(BaseRepository):
    def __init__(self, db: Session):
        self.db = db

    # SELECT * FROM cart_items WHERE id = ?   (None if not found)
    def get_by_id(self, item_id: int):
        return self.db.get(CartItem, item_id)

    # SELECT * FROM cart_items   (every line of every customer; part of the contract)
    def list(self):
        return self.db.scalars(select(CartItem)).all()

    # INSERT a new cart line
    def add(self, line: CartItem):
        self.db.add(line)
        self.db.commit()
        self.db.refresh(line)
        return line

    # Save a changed quantity
    def update(self, line: CartItem):
        self.db.commit()
        self.db.refresh(line)
        return line

    # DELETE one cart line
    def delete(self, line: CartItem):
        self.db.delete(line)
        self.db.commit()

    # EXTRA: one customer's cart, oldest line first.
    # selectinload loads all the lines' dishes in ONE extra query and all
    # their sizes in ONE more (no "one query per line" N+1 problem).
    def get_lines(self, user_id: int):
        query = (
            select(CartItem)
            .where(CartItem.user_id == user_id)
            .options(selectinload(CartItem.menu_item), selectinload(CartItem.size))
            .order_by(CartItem.id)
        )
        return self.db.scalars(query).all()

    # EXTRA: DELETE FROM cart_items WHERE user_id = ?  (empties the whole cart)
    # commit=False (NEW, #41 part 2): don't save yet, so the delete can go into the SAME
    # transaction as "order paid" (the order repository commits both together).
    def clear(self, user_id: int, commit: bool = True):
        self.db.execute(delete(CartItem).where(CartItem.user_id == user_id))
        if commit:
            self.db.commit()
