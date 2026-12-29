# status_mover.py (#32)
# Plays the restaurant and the rider for the demo:
#   reads "order_paid"                    -> order becomes Preparing
#   then, about once a second, checks the clock:
#     pickup_at passed                    -> Out for delivery
#     estimated_delivery_at passed        -> Delivered
# The times were saved at payment (#54), so the steps match the countdown on the order page.
# NEW (#128): on "order_paid" it also plans the rider's route for the live map (route_service.py).
# Run it in its own terminal (with the venv active):  python -m consumers.status_mover

import logging

from app.config import settings
from app.database import SessionLocal
from app.event_publisher import KafkaEventPublisher
from app.repositories.order_repository import OrderRepository
from app.services.order_status_service import OrderStatusService
from app.circuit_breaker import CircuitBreaker                       # NEW (#128)
from app.postcode_client import PostcodeClient                       # NEW (#128)
from app.route_client import OpenRouteServiceClient                  # NEW (#128)
from app.services.route_service import RouteService                  # NEW (#128)
from consumers.runner import run

# Models used by the order relationships must be imported so SQLAlchemy knows them
import app.models  # noqa: F401

logger = logging.getLogger("status_mover")
publisher = KafkaEventPublisher(settings.kafka_bootstrap_servers)
# NEW (#128): ONE route client and ONE postcode client for this program, each with its own
# circuit breaker, shared by every order
route_client = OpenRouteServiceClient(settings.ors_api_key, CircuitBreaker())
postcode_client = PostcodeClient(CircuitBreaker())


# One event: a fresh database session each time, closed afterwards (the "with" block)
def handle(event: dict):
    with SessionLocal() as db:
        # NEW (#128): plan the rider's route FIRST, so it is already saved when the
        # "order_preparing" event makes the order page reload. Never raises a route
        # problem (Rule 4 falls back to a straight line), so it can't stop the status move.
        if event.get("event") == "order_paid":
            RouteService(OrderRepository(db), postcode_client, route_client).plan_route(
                event["order_id"])
        OrderStatusService(OrderRepository(db), publisher).handle_event(event)


# About once a second: move every order whose next time has passed
def move_due_orders():
    with SessionLocal() as db:
        moved = OrderStatusService(OrderRepository(db), publisher).move_due_orders()
    if moved:
        logger.info("moved %d order(s) to the next step", moved)


if __name__ == "__main__":
    run("status-mover", handle, on_idle=move_due_orders)
