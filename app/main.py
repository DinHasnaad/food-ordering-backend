# main.py
# Starting point of the backend. Creates the FastAPI app and plugs in the routers.

from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.routers import users
from app.routers import admin
from app.routers import profile
from fastapi.middleware.cors import CORSMiddleware
from app.config import settings

from app.live_updates import live_updates
from app.assistant.tracing import turn_on_tracing     # NEW (RAG step R5)
from app.security_headers import add_security_headers  # NEW (#12)
from app.metrics import record_request_metrics          # NEW (#105)
from app.database_errors import DATABASE_DOWN_ERRORS, database_down_handler   # NEW (#122)
from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor   # NEW (step 47)
from app.database import engine                                         # NEW (step 47)
from app.telemetry import instrument_libraries, start_tracing           # NEW (step 47)
from app.loki_logs import start_logging                                  # NEW (step 48)


# NEW (#32) LIFESPAN: code that runs once when the API starts (before "yield")
# and once when it stops (after "yield").
# On start: begin watching Kafka for order changes, for the live order pages.
@asynccontextmanager
async def lifespan(app: FastAPI):
    # NEW (#105 step 48): log lines to Loki too (with the trace ID), only if LOKI_URL is
    # set in .env. First, so the start-up lines below are sent as well.
    start_logging("snacktrack-api")
    live_updates.start(settings.kafka_bootstrap_servers)
    # NEW (RAG step R5): LangSmith tracing for the assistant, only if switched on in .env.
    # Done here (on start) and not when the file is imported, so the tests (which don't
    # run the lifespan) never send traces.
    turn_on_tracing()
    # NEW (#105 step 47): OpenTelemetry traces to Tempo, only if OTEL_EXPORTER_OTLP_ENDPOINT
    # is set in .env. Here (on start), so the tests never send traces.
    start_tracing("snacktrack-api")
    yield
    live_updates.stop()


app = FastAPI(title="SnackTrack API", lifespan=lifespan)

# CORS: which websites may call this API from a browser (#12).
# The list comes from FRONTEND_ORIGINS in .env (see config.py), not hard-coded:
# "a,b" -> ["a", "b"]  (split at each comma, spaces trimmed)
allowed_origins = [origin.strip() for origin in settings.frontend_origins.split(",")]

app.add_middleware(
    CORSMiddleware,
    allow_origins=allowed_origins,
    allow_credentials=True,       # allow the login token to be sent
    allow_methods=["*"],          # GET, POST, PUT, DELETE...
    allow_headers=["*"],          # e.g. the Authorization header with the token
)

# NEW (#12): security headers on EVERY response (see security_headers.py).
# Added AFTER CORS, so it is the outer layer and even CORS answers get the headers.
app.middleware("http")(add_security_headers)

# NEW (#105): count and time EVERY request for /metrics (see metrics.py).
# Added LAST, so it is the outermost layer and its timer covers everything inside.
app.middleware("http")(record_request_metrics)

# NEW (#122): PostgreSQL can't be reached -> a friendly 503 instead of a raw 500
# (see database_errors.py). One handler for each kind of "database down" error.
for error_class in DATABASE_DOWN_ERRORS:
    app.add_exception_handler(error_class, database_down_handler)

# NEW (#105 step 47): automatic spans for every request, every SQL query and every outside
# HTTP call (see telemetry.py). /metrics, /health, the live stream and the map tiles (#128)
# are left out: they are called all the time and would bury the interesting traces.
# exclude_spans: no extra tiny "http send"/"http receive" spans for every chunk of a response
instrument_libraries(engine)
FastAPIInstrumentor.instrument_app(app,
                                   excluded_urls="metrics,health,api/live/orders,api/map/tiles",
                                   exclude_spans=["send", "receive"])

# Add the /api/auth routes from routers/users.py
app.include_router(users.router)

app.include_router(admin.router)    # /api/admin routes (admins only)
app.include_router(profile.router)  # /api/users/me (view and edit own profile)
from app.routers import restaurants
app.include_router(restaurants.router)  # /api/restaurants (browse menus, no login)
from app.routers import location
app.include_router(location.router)     # /api/location (postcode search, no login) (#17)
from app.routers import cart
app.include_router(cart.router)         # /api/cart (the logged-in customer's cart) (#15)
from app.routers import orders
app.include_router(orders.router)       # /api/checkout and /api/orders (#41)
from app.routers import live
app.include_router(live.router)         # NEW: /api/live/orders, order changes pushed live (#32)
# MOVED (#136): /api/notifications (the bell) is now the notification MICROSERVICE on
# port 8001 (notification-service/ folder), not part of this API any more
from app.routers import ratings
app.include_router(ratings.router)      # NEW: rate a delivered order + restaurant ratings (#38)
from app.routers import assistant
app.include_router(assistant.router)    # NEW: /api/assistant/ask, the "Ask SnackTrack" assistant (#96)
from app.restaurant import router as owner_router   # NEW (#44): the restaurant/ folder
app.include_router(owner_router.router)        # NEW: /api/owner/restaurants, a restaurant owner's own restaurants (#44)
from app.admin import router as admin_review_router   # NEW (#47): the admin/ folder
app.include_router(admin_review_router.router)  # NEW: /api/admin/pending + approve/reject restaurants and dishes (#47)
from app.routers import health
app.include_router(health.router)       # NEW: GET /health and GET /metrics (#105)

from app.routers import map_tiles
app.include_router(map_tiles.router)    # NEW: GET /api/map/tiles/... map pictures (#128)
