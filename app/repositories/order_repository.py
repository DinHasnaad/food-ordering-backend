# order_repository.py
# The ONLY place that reads or writes the "orders" and "order_items" tables.
# It follows the BaseRepository contract (the 5 methods) and adds
# create_with_items, which saves an order AND its lines in ONE transaction.

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.models.order import Order
from app.repositories.base import BaseRepository


class OrderRepository(BaseRepository):
    def __init__(self, db: Session):
        self.db = db

    # SELECT * FROM orders WHERE id = ?  (with its lines)
    def get_by_id(self, item_id: int):
        query = select(Order).where(Order.id == item_id).options(selectinload(Order.items))
        return self.db.scalars(query).first()

    # SELECT * FROM orders
    def list(self):
        return self.db.scalars(select(Order)).all()

    def add(self, order: Order):
        self.db.add(order)
        self.db.commit()
        self.db.refresh(order)
        return order

    def update(self, order: Order):
        self.db.commit()
        self.db.refresh(order)
        return order

    def delete(self, order: Order):
        self.db.delete(order)
        self.db.commit()

    # EXTRA (#41): save the order and ALL its lines as ONE transaction (ACID "Atomicity").
    # Nothing is written for real until commit(). If anything goes wrong before or
    # during commit, rollback() throws the whole lot away, so we never end up with
    # an order that has only some of its lines.
    def create_with_items(self, order: Order, items: list):
        try:
            order.items = items        # the relationship links each line to this order
            self.db.add(order)         # adds the order AND its lines (they come along with it)
            self.db.commit()           # save everything together
        except Exception:
            self.db.rollback()         # undo EVERYTHING from this transaction
            raise                      # pass the error on, so the caller knows it failed
        self.db.refresh(order)
        return order
