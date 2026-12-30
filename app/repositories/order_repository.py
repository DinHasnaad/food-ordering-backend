# order_repository.py
# The ONLY place that reads or writes the "orders", "order_items" and "payments" tables.
# It follows the BaseRepository contract (the 5 methods) and adds
# create_with_items (order + lines + payment in ONE transaction) and
# mark_paid (order paid + payment succeeded in ONE transaction),
# and (#32) set_status + list_due_to_move for the status mover,
# and (#34) mark_cancelled (order cancelled + payment refunded in ONE transaction),
# and list_for_restaurants (the owner's Orders tab).

from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session, selectinload

from app.models.order import Order
from app.repositories.base import BaseRepository


class OrderRepository(BaseRepository):
    def __init__(self, db: Session):
        self.db = db

    # SELECT * FROM orders WHERE id = ?  (with its lines, payments and restaurant)
    def get_by_id(self, item_id: int):
        query = (select(Order).where(Order.id == item_id)
                 .options(selectinload(Order.items), selectinload(Order.payments),
                          selectinload(Order.restaurant)))
        return self.db.scalars(query).first()

    # EXTRA (#33): one customer's orders, newest first, with payments and restaurant
    # (selectinload = 1 extra query for all payments and 1 for all restaurants, no N+1)
    def list_for_user(self, user_id: int):
        query = (select(Order).where(Order.user_id == user_id)
                 .options(selectinload(Order.payments), selectinload(Order.restaurant),
                          selectinload(Order.rating))      # NEW (#38): my stars on My orders
                 .order_by(Order.id.desc()))
        return self.db.scalars(query).all()

    # NEW (owner orders): the PAID orders of some restaurants since a time, newest first,
    # with their dishes and restaurant (selectinload: 1 extra query each, no N+1).
    # "status != pending" = never the orders that were started but not paid for.
    def list_for_restaurants(self, restaurant_ids: list[int], since):
        if not restaurant_ids:
            return []
        query = (select(Order)
                 .where(Order.restaurant_id.in_(restaurant_ids),
                        Order.status != "pending",
                        Order.paid_at >= since)
                 .options(selectinload(Order.items), selectinload(Order.restaurant))
                 .order_by(Order.paid_at.desc()))
        return self.db.scalars(query).all()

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

    # EXTRA (#41): save the order, ALL its lines AND its payment row as ONE transaction
    # (ACID "Atomicity"). Nothing is written for real until commit(). If anything goes
    # wrong before or during commit, rollback() throws the whole lot away, so we never
    # end up with an order that has only some of its lines, or no payment row.
    def create_with_items(self, order: Order, items: list, payment=None):
        try:
            order.items = items            # the relationship links each line to this order
            if payment is not None:
                order.payments = [payment] # NEW (#41 part 2): the payment row comes along too
            self.db.add(order)             # adds the order AND its lines and payment
            self.db.commit()               # save everything together
        except Exception:
            self.db.rollback()             # undo EVERYTHING from this transaction
            raise                          # pass the error on, so the caller knows it failed
        self.db.refresh(order)
        return order

    # EXTRA (#41 part 2): the order becomes "paid" and its payment "succeeded", in ONE commit.
    # Any other change waiting in the SAME session (the service empties the cart just
    # before calling this) is saved in this same commit, or thrown away with it.
    def mark_paid(self, order: Order, payment):
        try:
            order.status = "paid"
            payment.status = "succeeded"
            self.db.commit()
        except Exception:
            self.db.rollback()
            raise
        self.db.refresh(order)
        return order

    # EXTRA (#41 part 2): remember that a card was declined. The order stays "pending",
    # so the customer can try again with the same payment.
    def mark_payment_failed(self, payment):
        payment.status = "failed"
        self.db.commit()


    # NEW (#34): the order becomes "cancelled" and its payment "refunded", in ONE commit,
    # so there is never a cancelled order whose payment still says "succeeded"
    def mark_cancelled(self, order: Order, payment, refund_ref: str, cancelled_at):
        try:
            order.status = "cancelled"
            order.cancelled_at = cancelled_at
            payment.status = "refunded"
            payment.refund_ref = refund_ref
            self.db.commit()
        except Exception:
            self.db.rollback()
            raise
        self.db.refresh(order)
        return order

    # NEW (#32): change an order's status, e.g. "paid" -> "preparing", and save it
    def set_status(self, order: Order, status: str):
        try:
            order.status = status
            self.db.commit()
        except Exception:
            self.db.rollback()
            raise
        self.db.refresh(order)
        return order

    # NEW (#128): save the customer's point and the rider's route, all in one commit
    def save_route(self, order: Order, lat: float, lng: float, points: list,
                   source: str, miles: float | None):
        try:
            order.delivery_lat = lat
            order.delivery_lng = lng
            order.route_points = points
            order.route_source = source
            order.route_miles = miles
            self.db.commit()
        except Exception:
            self.db.rollback()
            raise
        self.db.refresh(order)
        return order

    # NEW (#32): orders whose next step is due:
    #   preparing        AND pickup_at has passed             -> rider picks it up
    #   out_for_delivery AND estimated_delivery_at has passed -> at the door
    # SELECT * FROM orders WHERE (status='preparing' AND pickup_at <= now)
    #                         OR (status='out_for_delivery' AND estimated_delivery_at <= now)
    def list_due_to_move(self, now):
        query = (select(Order)
                 .where(or_(and_(Order.status == "preparing", Order.pickup_at <= now),
                            and_(Order.status == "out_for_delivery",
                                 Order.estimated_delivery_at <= now)))
                 .options(selectinload(Order.restaurant)))
        return list(self.db.scalars(query).all())
