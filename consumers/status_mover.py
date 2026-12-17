# status_mover.py (#32)
# Plays the restaurant and the rider for the demo:
#   reads "order_paid"                    -> order becomes Preparing
#   then, about once a second, checks the clock:
#     pickup_at passed                    -> Out for delivery
#     estimated_delivery_at passed        -> Delivered
# The times were saved at payment (#54), so the steps match the countdown on the order page.
# Run it in its own terminal (with the venv active):  python -m consumers.status_mover

import logging

from app.config import settings
from app.database import SessionLocal
from app.event_publisher import KafkaEventPublisher
from app.repositories.order_repository import OrderRepository
from app.services.order_status_service import OrderStatusService
from consumers.runner import run

# Models used by the order relationships must be imported so SQLAlchemy knows them
import app.models  # noqa: F401

logger = logging.getLogger("status_mover")
publisher = KafkaEventPublisher(settings.kafka_bootstrap_servers)


# One event: a fresh database session each time, closed afterwards (the "with" block)
def handle(event: dict):
    with SessionLocal() as db:
        OrderStatusService(OrderRepository(db), publisher).handle_event(event)


# About once a second: move every order whose next time has passed
def move_due_orders():
    with SessionLocal() as db:
        moved = OrderStatusService(OrderRepository(db), publisher).move_due_orders()
    if moved:
        logger.info("moved %d order(s) to the next step", moved)


if __name__ == "__main__":
    run("status-mover", handle, on_idle=move_due_orders)
