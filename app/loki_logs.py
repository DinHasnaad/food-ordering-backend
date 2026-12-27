# loki_logs.py (#105 observability, step 48)
# LOGS to Loki, with the TRACE ID on every line.
#
# Until now each program printed its log lines only in its own terminal window (5 windows).
# Now every line ALSO goes to LOKI (in docker-compose.yml), so Grafana shows the logs of
# ALL programs in one place, and can filter them, e.g. every line about order ST-10004.
#
# The useful part: a line written while a request or a Kafka event is being handled gets
# that request's TRACE ID (from step 47). Example, one payment:
#   snacktrack-api  Sent order_paid for ST-10004 to food-orders       trace_id=829a90a0...
#   status-mover    status-mover read order_paid for ST-10004         trace_id=829a90a0...
#   emails          attempt 1 of 3 failed for ST-10004: ...           trace_id=829a90a0...
# So in Grafana: trace in Tempo -> "Logs for this span" -> its log lines, and from a log
# line -> "Trace" button -> the whole trace.
#
# How: Python's normal "logging" module stays exactly as it is (logger.info(...) etc.).
# start_logging() adds ONE extra handler (a "logging handler" = where log lines go) that
# sends each line to Loki with OTLP, the same OpenTelemetry protocol as the traces.
# Switched on only when LOKI_URL is set in .env (e.g. http://localhost:3100).
# Empty = no logs sent (the tests never send anything).

import logging

from opentelemetry.exporter.otlp.proto.http.log_exporter import OTLPLogExporter
from opentelemetry.instrumentation.logging.handler import LoggingHandler
from opentelemetry.sdk.logs import LoggerProvider
from opentelemetry.sdk.logs.export import BatchLogRecordProcessor
from opentelemetry.sdk.resources import Resource

from app.config import settings

logger = logging.getLogger(__name__)

# The loggers that are OURS: all their INFO lines go to Loki.
# ("status_mover" is the status mover's own logger; "uvicorn.error" = uvicorn's start-up
# lines and crashes. uvicorn's one-line-per-request "access" log is left out: the traces
# already show every request.)
OUR_LOGGERS = ("app", "consumers", "status_mover", "uvicorn.error")


# A logging FILTER decides which lines a handler takes (True = take it).
# Rule 1: every line from our own code (INFO and above).
# Rule 2: from other libraries (Kafka, SQLAlchemy, httpx...) only WARNING and above,
#         so Loki isn't filled with their chatty INFO lines.
def keep_line(record: logging.LogRecord) -> bool:
    if record.name.startswith(OUR_LOGGERS):
        return True                                     # Rule 1
    return record.levelno >= logging.WARNING            # Rule 2


# Makes the handler that turns a Python log line into an OpenTelemetry log record.
# LoggingHandler adds the trace ID and span ID of the CURRENT span by itself.
def make_loki_handler(provider: LoggerProvider) -> logging.Handler:
    handler = LoggingHandler(level=logging.INFO, logger_provider=provider)
    handler.addFilter(keep_line)
    return handler


# Called when a program STARTS (API lifespan, consumer run()), like start_tracing().
# Returns True if logs are now sent to Loki.
def start_logging(service_name: str) -> bool:
    url = settings.loki_url
    if not url:
        return False
    # service.name becomes the "service_name" label in Loki (pick the program in Grafana)
    provider = LoggerProvider(resource=Resource.create({"service.name": service_name}))
    # BatchLogRecordProcessor: lines are collected and sent in the BACKGROUND every few
    # seconds, so logging never waits for Loki (and Loki being down never breaks the app)
    provider.add_log_record_processor(BatchLogRecordProcessor(
        OTLPLogExporter(endpoint=f"{url.rstrip('/')}/otlp/v1/logs")))
    handler = make_loki_handler(provider)

    root = logging.getLogger()
    if not root.handlers:
        # The API (uvicorn) sets up only uvicorn's own loggers. Give the root logger a
        # normal terminal handler too, so our lines still show in the terminal window
        # (without it, adding the Loki handler would hide our warnings from the terminal).
        console = logging.StreamHandler()
        console.setFormatter(logging.Formatter("%(asctime)s %(name)s: %(message)s"))
        root.addHandler(console)
    root.addHandler(handler)                       # every logger's lines reach the root...
    logging.getLogger("uvicorn").addHandler(handler)   # ...except uvicorn's (it stops them)
    for name in OUR_LOGGERS:                       # make sure our INFO lines are not dropped
        if logging.getLogger(name).level == logging.NOTSET:
            logging.getLogger(name).setLevel(logging.INFO)
    logger.info("Logs on: %s sends logs to %s", service_name, url)
    return True
