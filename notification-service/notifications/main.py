# main.py (notification-service)
# The starting point of the notification MICROSERVICE: its own FastAPI app on port 8001.
# It is a separate program from the main SnackTrack API (port 8000):
#   - its own code (this folder; nothing is imported from the main API's app/ folder)
#   - its own database (MongoDB database snacktrack_notifications)
#   - its own API (the bell) and its own Kafka consumer group
# The two services only talk through Kafka events: the main API publishes "order_paid",
# "order_preparing"..., and this service listens and turns them into bell notifications.
#
# Run on the laptop (from inside the notification-service folder, backend venv active):
#   python -m uvicorn notifications.main:app --port 8001
# Or in Docker (from the repo root):  docker compose up -d --build notification-service

from contextlib import asynccontextmanager

from fastapi import FastAPI, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest
from pymongo.errors import PyMongoError

from notifications import router as notification_router
from notifications.config import settings
from notifications.consumer import OrderEventConsumer
from notifications.mongo import create_indexes
from notifications.observability import start_logging, start_tracing
from notifications.service import NotificationService
from notifications.repository import NotificationRepository, OrderTimelineRepository

consumer = None


# LIFESPAN: runs once when the service starts (before "yield") and once when it stops
@asynccontextmanager
async def lifespan(app: FastAPI):
    global consumer
    start_logging()                 # log lines to Loki too (only if LOKI_URL is set)
    start_tracing()                 # traces to Tempo (only if OTEL_EXPORTER_OTLP_ENDPOINT is set)
    db = notification_router.mongo_db
    try:
        create_indexes(db)          # TTL + bell index (safe to run every time)
    except PyMongoError as error:   # MongoDB not up yet: the API still starts (Rule 5)
        app.state.index_error = str(error)
    if settings.kafka_consumer_enabled:
        service = NotificationService(NotificationRepository(db), OrderTimelineRepository(db))
        consumer = OrderEventConsumer(settings.kafka_bootstrap_servers, settings.kafka_group_id,
                                      service.handle_event)
        consumer.start()            # the Kafka consumer runs in a background thread
    yield
    if consumer is not None:
        consumer.stop()


app = FastAPI(title="SnackTrack Notification Service", lifespan=lifespan)

# CORS: the React frontend (another address) may call this service from the browser
app.add_middleware(
    CORSMiddleware,
    allow_origins=[origin.strip() for origin in settings.frontend_origins.split(",")],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# A span for every request (the Tempo trace), except the two called every few seconds
FastAPIInstrumentor.instrument_app(app, excluded_urls="metrics,health", exclude_spans=["send", "receive"])

app.include_router(notification_router.router)


# GET /health -> is this service working, and can it reach its database?
# (On Kubernetes this is the readiness probe: no traffic is sent to a pod that isn't ready.)
@app.get("/health", tags=["Observability"])
def health():
    try:
        notification_router.mongo_db.command("ping")
        mongodb = "up"
    except PyMongoError:
        mongodb = "down"
    consumer_running = consumer is not None and consumer.thread is not None and consumer.thread.is_alive()
    body = {"service": "notification-service",
            "status": "ok" if mongodb == "up" else "down",
            "mongodb": mongodb,
            "kafka_consumer": "running" if consumer_running else "off"}
    # 503 = not ready (MongoDB down): the bell can't work without its database
    return JSONResponse(body, status_code=200 if mongodb == "up" else 503)


# GET /metrics -> this service's metrics in the Prometheus text format
@app.get("/metrics", tags=["Observability"])
def metrics():
    return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)
