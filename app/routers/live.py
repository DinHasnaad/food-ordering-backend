# live.py (routes) (#32)
# GET /api/live/orders -> a Server-Sent Events (SSE) stream.
# The browser opens it once with EventSource and keeps it open. Every time ANY order
# changes in Kafka, this sends one line like:
#     data: 12
# (12 = the order id). The page checks if it is showing order 12, and if so reloads it.
#
# Why no login here: the browser's EventSource can't send the Authorization header.
# That's fine because the stream only says WHICH order id changed, nothing about it.
# The order itself is still loaded with the normal logged-in GET /api/orders/12,
# which gives 404 if it isn't your order.

from fastapi import APIRouter
from fastapi.sse import EventSourceResponse

from app.live_updates import live_updates

router = APIRouter(prefix="/api/live", tags=["Live updates"])


# response_class=EventSourceResponse + "yield" = FastAPI sends each yielded value as an
# SSE message, and every 15 s sends a small "ping" so the connection stays open.
@router.get("/orders", response_class=EventSourceResponse)
async def live_orders():
    queue = live_updates.add_listener()      # this browser's own waiting line
    try:
        while True:
            order_id = await queue.get()     # wait (without blocking) for the next change
            yield order_id                   # -> "data: 12"
    finally:
        # The browser left (page closed or moved on): stop sending to it
        live_updates.remove_listener(queue)
