# telemetry.py (#105 observability, step 47)
# TRACES with OpenTelemetry (OTel), the industry standard for tracing.
#
# A TRACE is the story of ONE piece of work, e.g. "customer confirms payment":
#   POST /api/orders/12/confirm-payment          (the whole request, 180 ms)
#     ├─ SELECT orders ...                       (a database query, 3 ms)
#     ├─ GET api.stripe.com/v1/payment_intents   (the call to Stripe, 120 ms)
#     ├─ UPDATE orders ...                       (3 ms)
#     └─ publish order_paid                      (to Kafka)
#          └─ status-mover handle order_paid     (in ANOTHER program, a moment later)
#               └─ publish order_preparing
#                    ├─ notifications handle order_preparing
#                    └─ emails handle ...
# Each line is a SPAN (one step, with its start time and how long it took). All spans of
# one trace share the same TRACE ID, so Grafana can draw them as one timeline.
#
# Where they go: every program sends its spans to TEMPO (in docker-compose.yml), and
# Grafana reads Tempo. Switched on only when OTEL_EXPORTER_OTLP_ENDPOINT is set in .env
# (e.g. http://localhost:4318). Empty = no tracing (the tests never send anything).
#
# Two parts:
#   instrument_libraries() - ALWAYS called. Adds automatic spans for SQL queries (our own
#       small SQLAlchemy listener below) and calls made with "requests" (Stripe,
#       postcodes.io, OS Places). FastAPI requests are added in main.py.
#       Until start_tracing() runs these spans are "no-op": almost free, never sent.
#   start_tracing(name)    - called when a program STARTS (API lifespan, consumer run()).
#       Sets where spans are sent and the program's name ("service.name") shown in Grafana.

import logging

from opentelemetry import propagate, trace
from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
from opentelemetry.instrumentation.requests import RequestsInstrumentor
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor
from opentelemetry.trace import SpanKind
from sqlalchemy import event

from app.config import settings

logger = logging.getLogger(__name__)

# The tracer SnackTrack's own code uses for its hand-made spans (Kafka publish / handle)
tracer = trace.get_tracer("snacktrack")

_libraries_done = False


def instrument_libraries(engine):
    global _libraries_done
    if _libraries_done:                        # only once per program
        return
    trace_sql_queries(engine)                  # a span for every SQL query
    RequestsInstrumentor().instrument()        # a span for every outside HTTP call
    _libraries_done = True


# A span for every SQL query, using SQLAlchemy EVENTS: SQLAlchemy calls our function just
# BEFORE and just AFTER it runs each query. (The ready-made OTel SQLAlchemy package also
# loads SQLAlchemy's async part, which needs "greenlet", a compiled library; these few
# lines do the same job for our normal, non-async engine.)
def trace_sql_queries(engine):
    @event.listens_for(engine, "before_cursor_execute")
    def start_query_span(conn, cursor, statement, parameters, context, executemany):
        # Only queries that are PART of something (a request or a Kafka event) get a span.
        # The status mover checks the database every few seconds for orders due to move;
        # without this check each of those checks would be its own tiny trace in Tempo.
        if not trace.get_current_span().is_recording():
            return
        # The span is named after the first word (SELECT / INSERT / UPDATE / DELETE).
        # Only the SQL TEXT is recorded, never the values (no emails or passwords in traces).
        span = tracer.start_span(statement.split(None, 1)[0].upper(), kind=SpanKind.CLIENT,
                                 attributes={"db.system": "postgresql",
                                             "db.statement": statement[:500]})
        context._otel_span = span              # remember it until the query has finished

    @event.listens_for(engine, "after_cursor_execute")
    def end_query_span(conn, cursor, statement, parameters, context, executemany):
        span = getattr(context, "_otel_span", None)
        if span is not None:
            span.end()

    # A query that FAILED: close its span too, marked as an error
    @event.listens_for(engine, "handle_error")
    def end_failed_query_span(exception_context):
        span = getattr(exception_context.execution_context, "_otel_span", None)
        if span is not None:
            span.record_exception(exception_context.original_exception)
            span.set_status(trace.Status(trace.StatusCode.ERROR))
            span.end()


# Returns True if tracing was switched on
def start_tracing(service_name: str) -> bool:
    endpoint = settings.otel_exporter_otlp_endpoint
    if not endpoint:
        return False
    provider = TracerProvider(resource=Resource.create({"service.name": service_name}))
    # BatchSpanProcessor: spans are collected and sent in the BACKGROUND every few seconds,
    # so a request never waits for Tempo (and Tempo being down never breaks the app)
    provider.add_span_processor(BatchSpanProcessor(
        OTLPSpanExporter(endpoint=f"{endpoint.rstrip('/')}/v1/traces")))
    trace.set_tracer_provider(provider)
    logger.info("Tracing on: %s sends traces to %s", service_name, endpoint)
    return True


# ---- Passing the trace ID through Kafka ----
# HTTP calls carry the trace ID in a header called "traceparent", e.g.
#   traceparent: 00-4bf92f3577b34da6a3ce929d0e0e4736-00f067aa0ba902b7-01
# Kafka messages have headers too, so we put the SAME header on every event we send,
# and the consumer reads it back. That is what joins the API and the consumers into ONE trace.

# Before sending: the current trace as Kafka headers [("traceparent", b"00-...")]
def trace_headers() -> list[tuple[str, bytes]]:
    carrier: dict[str, str] = {}
    propagate.inject(carrier)                  # fills carrier["traceparent"] (if tracing)
    return [(name, value.encode()) for name, value in carrier.items()]


# After reading: Kafka headers -> the trace they belong to (to continue it)
def context_from_headers(headers):
    carrier = {name: value.decode() for name, value in (headers or []) if value is not None}
    return propagate.extract(carrier)
