# observability.py (notification-service)
# Metrics, traces and logs for THIS service, the same three as the main API (#105),
# so the microservice still shows up in Prometheus, Grafana, Tempo and Loki.
#
# METRICS (Prometheus reads GET /metrics on port 8001):
#   snacktrack_notification_events_total{result}  events read: "saved", "ignored", "dead_letter"
#   snacktrack_dead_letter_messages_total{consumer} the SAME name as the main API's consumers,
#                                                    so the System health page and Grafana count it
#   plus CPU and memory of this program (prometheus_client adds these by itself on Linux/Docker)
# TRACES (only if OTEL_EXPORTER_OTLP_ENDPOINT is set): the trace ID arrives in the Kafka
#   event's "traceparent" header, so this service's work appears UNDER the main API request
#   that sent the event, as one trace across two services.
# LOGS (only if LOKI_URL is set): every log line also goes to Loki, with the trace ID.

import logging

from opentelemetry import propagate, trace
from opentelemetry.exporter.otlp.proto.http.log_exporter import OTLPLogExporter
from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
from opentelemetry.instrumentation.logging.handler import LoggingHandler
from opentelemetry.sdk.logs import LoggerProvider
from opentelemetry.sdk.logs.export import BatchLogRecordProcessor
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor
from prometheus_client import Counter

from notifications.config import settings

SERVICE_NAME = "notification-service"      # the name shown in Grafana, Tempo and Loki

logger = logging.getLogger(__name__)
tracer = trace.get_tracer(SERVICE_NAME)

# ---- Metrics ----
EVENTS = Counter("snacktrack_notification_events", "Order events read by the notification service",
                 ["result"])
DEAD_LETTER_MESSAGES = Counter(
    "snacktrack_dead_letter_messages",
    "Kafka events that failed 3 times and went to the dead-letter topic",
    ["consumer"],
)


# ---- Traces ----
# Returns True if tracing was switched on
def start_tracing() -> bool:
    endpoint = settings.otel_exporter_otlp_endpoint
    if not endpoint:
        return False
    provider = TracerProvider(resource=Resource.create({"service.name": SERVICE_NAME}))
    # Spans are sent in the BACKGROUND, so Tempo being slow or down never slows the service
    provider.add_span_processor(BatchSpanProcessor(
        OTLPSpanExporter(endpoint=f"{endpoint.rstrip('/')}/v1/traces")))
    trace.set_tracer_provider(provider)
    logger.info("Tracing on: sending traces to %s", endpoint)
    return True


# Kafka headers [("traceparent", b"00-...")] -> the trace they belong to (to continue it)
def context_from_headers(headers):
    carrier = {name: value.decode() for name, value in (headers or []) if value is not None}
    return propagate.extract(carrier)


# ---- Logs ----
# Returns True if log lines are now also sent to Loki
def start_logging() -> bool:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s: %(message)s")
    logging.getLogger("kafka").setLevel(logging.ERROR)     # hide kafka-python's chatter
    url = settings.loki_url
    if not url:
        return False
    provider = LoggerProvider(resource=Resource.create({"service.name": SERVICE_NAME}))
    provider.add_log_record_processor(BatchLogRecordProcessor(
        OTLPLogExporter(endpoint=f"{url.rstrip('/')}/otlp/v1/logs")))
    # LoggingHandler adds the trace ID of the current span to each line by itself
    logging.getLogger().addHandler(LoggingHandler(level=logging.INFO, logger_provider=provider))
    logger.info("Logs on: sending logs to %s", url)
    return True
