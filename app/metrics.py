# metrics.py (#105 observability)
# The app's METRICS: numbers that only ever count up (Counter) or record how long
# something took (Histogram). Prometheus reads them every 15 seconds from GET /metrics
# and keeps the history, so Grafana can draw graphs like "requests per second".
#
# prometheus_client keeps every metric in memory inside THIS program. That's why the
# API and each Kafka consumer show their OWN numbers on their OWN /metrics page.
#
# Names follow the Prometheus rules: app prefix "snacktrack_", the unit at the end
# ("_seconds"), and a Counter gets "_total" added automatically.
# Labels (the list in square brackets) split one metric into groups, e.g. one number
# per endpoint and status code. Keep labels to a SMALL set of values: never put an
# order id or an email in a label (every new value = a new series in Prometheus).

import time
from datetime import datetime, timezone

from fastapi import Request
from prometheus_client import Counter, Histogram

from app.process_metrics import turn_on_process_metrics   # NEW (step 46)

# NEW (step 46): CPU and memory of this program, also on Windows (see process_metrics.py)
turn_on_process_metrics()

# NEW (step 44): when this program started. Counters start at 0 on every start, so the
# admin's System health page says "since 14:05" next to every number.
STARTED_AT = datetime.now(timezone.utc)

# NEW (step 44, moved here from consumers/runner.py): the port of each Kafka consumer's
# metrics page (http://127.0.0.1:<port>/metrics). The runner STARTS these pages; the
# System health page READS them to see if each consumer is running.
# CHANGED (#136): "notifications" is now the notification MICROSERVICE, whose metrics page
# is on its own API port 8001 (http://localhost:8001/metrics), not a consumer port.
CONSUMER_METRICS_PORTS = {"status-mover": 9101, "notifications": 8001, "emails": 9103}

# ---- Technical metrics: every API request ----
# How many requests, per method, endpoint and status code. Errors = status 4xx/5xx,
# so the error count and error rate come from this same counter (filter by status).
HTTP_REQUESTS = Counter(
    "snacktrack_http_requests",
    "API requests, by method, endpoint and status code",
    ["method", "path", "status"],
)

# How long each request took. A Histogram counts requests into "buckets" (under 0.05 s,
# under 0.1 s, ...), which lets Prometheus work out the average and the slowest 5% (p95).
HTTP_REQUEST_SECONDS = Histogram(
    "snacktrack_http_request_seconds",
    "How long API requests take, in seconds",
    ["method", "path"],
    buckets=(0.01, 0.05, 0.1, 0.25, 0.5, 1, 2.5, 5, 10),
)

# ---- Business metrics: what the shop is doing ----
ORDERS_PAID = Counter("snacktrack_orders_paid", "Orders paid (Stripe said succeeded)")
PAYMENTS_FAILED = Counter("snacktrack_payments_failed", "Payments that failed (card declined etc.)")
ASSISTANT_QUESTIONS = Counter(
    "snacktrack_assistant_questions",
    "Questions asked to the Ask SnackTrack assistant",
    ["endpoint"],                       # "ask" (RAG only) or "chat" (the agent)
)
DEAD_LETTER_MESSAGES = Counter(
    "snacktrack_dead_letter_messages",
    "Kafka events that failed 3 times and went to the dead-letter topic",
    ["consumer"],                       # the consumer group, e.g. "status-mover"
)

# Paths NOT measured:
#   /metrics           Prometheus reading it every 15 s would only measure itself
#   /api/live/orders   the live updates stream stays open for minutes, so its
#                      "response time" would make every graph look slow
SKIPPED_PATHS = {"/metrics", "/api/live/orders"}


# A MIDDLEWARE (like security_headers.py): runs around EVERY request, times it,
# then adds 1 to the request counter.
async def record_request_metrics(request: Request, call_next):
    start = time.perf_counter()
    response = await call_next(request)          # let the route answer first
    seconds = time.perf_counter() - start

    # The route TEMPLATE, e.g. "/api/orders/{order_id}", not "/api/orders/17":
    # one series per endpoint instead of one per order. FastAPI puts the matched route
    # in request.scope after call_next. No route (a 404 for an unknown page) -> "unmatched",
    # so random URLs can't create thousands of series.
    route = request.scope.get("route")
    path = getattr(route, "path", None) or "unmatched"

    if path not in SKIPPED_PATHS:
        HTTP_REQUESTS.labels(request.method, path, str(response.status_code)).inc()
        HTTP_REQUEST_SECONDS.labels(request.method, path).observe(seconds)
    return response
