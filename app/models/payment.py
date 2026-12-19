# payment.py (model)
# The payments table (#41 part 2): one row per Stripe payment for an order.
# We NEVER store card numbers. Stripe keeps the card; we only keep Stripe's
# reference for the payment (a PaymentIntent id like "pi_3Q...") and its status.

from sqlalchemy import Column, DateTime, ForeignKey, Integer, Numeric, String, func

from app.database import Base


class Payment(Base):
    __tablename__ = "payments"

    id = Column(Integer, primary_key=True)
    # ondelete="CASCADE": deleting an order deletes its payments too
    order_id = Column(Integer, ForeignKey("orders.id", ondelete="CASCADE"),
                      nullable=False, index=True)
    provider = Column(String(20), nullable=False, server_default="stripe")
    # Stripe's PaymentIntent id. unique=True: one Stripe payment can't belong to two rows
    provider_ref = Column(String(100), nullable=False, unique=True)
    amount = Column(Numeric(8, 2), nullable=False)              # in pounds, e.g. 13.02
    # "pending" (waiting for the card) -> "succeeded" or "failed"
    # -> "refunded" (NEW, #34: the money went back to the card after a cancel)
    status = Column(String(20), nullable=False, server_default="pending")
    # NEW (#34): Stripe's id for the refund (like "re_3Q..."). Empty = not refunded.
    # Kept so the refund can be found on the Stripe dashboard.
    refund_ref = Column(String(100), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
