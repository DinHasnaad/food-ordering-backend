# runner.py (#77)
# The loop every consumer shares, so each consumer file only says WHAT to do with an event:
#   1. read events from the food-orders topic as part of a consumer GROUP
#      (each group gets its own copy of every event: the status mover and the
#      notification consumer both see every order)
#   2. handle each event, trying up to 3 times if it fails
#   3. still failing -> put it on the dead-letter topic with the error, and move on
#      (one bad event must not block every order behind it)
#   4. commit the offsets: tell Kafka "this group has finished these events"
# NEW (#105): each consumer also shows its OWN metrics page (its own port, see
# METRICS_PORTS), because a consumer is a separate program from the API.

import logging
import time

from kafka import KafkaConsumer
from prometheus_client import start_http_server     # NEW (#105)
from opentelemetry import trace                       # NEW (step 47)
from opentelemetry.trace import SpanKind             # NEW (step 47)
from kafka.serializer import DefaultSerializer, JsonSerializer

from app.config import settings
from app.event_publisher import DEAD_LETTER_TOPIC, ORDER_TOPIC, KafkaEventPublisher
from app.metrics import CONSUMER_METRICS_PORTS, DEAD_LETTER_MESSAGES   # NEW (#105)
from app.database import engine                                        # NEW (step 47)
from app.telemetry import (context_from_headers, instrument_libraries,  # NEW (step 47)
                           start_tracing, tracer)
from app.loki_logs import start_logging                                 # NEW (step 48)

logger = logging.getLogger(__name__)

MAX_ATTEMPTS = 3        # the story says: retry 3 times, then dead letter
WAIT_SECONDS = 1        # pause between tries (e.g. the database was busy for a moment)

# NEW (#105): the port of each consumer's metrics page (http://localhost:<port>/metrics).
# The API's metrics are on 8000/metrics; Prometheus reads all four.
# CHANGED (step 44): the list now lives in app/metrics.py (the admin's System health page uses it too)
METRICS_PORTS = CONSUMER_METRICS_PORTS


# Try handle(event) up to 3 times. True = handled. False = sent to the dead-letter topic.
# Kept as its own function (no Kafka inside) so a test can check the retry rules.
def handle_with_retry(event: dict, handle, publisher, group_id: str,
                      wait_seconds: float = WAIT_SECONDS) -> bool:
    for attempt in range(1, MAX_ATTEMPTS + 1):
        try:
            handle(event)
            return True
        except Exception as error:
            logger.warning("%s: attempt %d of %d failed for %s: %s", group_id, attempt,
                           MAX_ATTEMPTS, event.get("order_number"), error)
            # NEW (step 47): each failed try shows on the trace in Tempo (with the error)
            trace.get_current_span().record_exception(error, attributes={"attempt": attempt})
            last_error = error
            if attempt < MAX_ATTEMPTS:
                time.sleep(wait_seconds)
    # All 3 tries failed: keep the event (plus why it failed) on the dead-letter topic,
    # so it can be looked at and replayed later instead of being lost
    publisher.publish(event.get("order_number", "unknown"),
                      {**event, "error": str(last_error), "failed_in": group_id},
                      topic=DEAD_LETTER_TOPIC)
    DEAD_LETTER_MESSAGES.labels(group_id).inc()      # NEW (#105): count it for Grafana
    # NEW (step 47): mark this consumer's span as FAILED, so Tempo shows it in red
    trace.get_current_span().set_status(trace.Status(trace.StatusCode.ERROR, "sent to dead letter"))
    logger.error("%s: sent %s to %s", group_id, event.get("order_number"), DEAD_LETTER_TOPIC)
    return False


# NEW (#122, found by the Grafana "program down" alert): run on_idle() WITHOUT letting an
# error stop the consumer. Before this, PostgreSQL being down for a moment crashed the
# status mover for good; now it logs a warning and simply tries again on the next loop
# (about a second later), so it carries on by itself when PostgreSQL is back.
# Returns True if on_idle worked, False if it failed this time.
def run_idle_safely(on_idle, group_id: str) -> bool:
    try:
        on_idle()
        return True
    except Exception as error:
        logger.warning("%s: idle work failed, will try again: %s", group_id, error)
        return False


# Run a consumer until Ctrl+C.
# handle(event)  = what to do with one event
# on_idle()      = optional; called after every poll (about once a second),
#                  the status mover uses it to move orders whose time has come
def run(group_id: str, handle, on_idle=None):
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s: %(message)s")
    logging.getLogger("kafka").setLevel(logging.ERROR)    # hide kafka-python's chatter
    # NEW (step 48): the same log lines also go to Loki (if LOKI_URL is set in .env),
    # under this consumer's name, e.g. "status-mover"
    start_logging(group_id)
    # NEW (#105): start this consumer's metrics page (a tiny web server in the background).
    # addr 127.0.0.1 = only this laptop can open it (no Windows Firewall pop-up).
    if group_id in METRICS_PORTS:
        start_http_server(METRICS_PORTS[group_id], addr="127.0.0.1")
        logger.info("%s metrics on http://localhost:%d/metrics", group_id, METRICS_PORTS[group_id])
    # NEW (step 47): traces. The consumer group name (e.g. "status-mover") is the
    # program's name in Grafana Tempo.
    instrument_libraries(engine)
    start_tracing(group_id)
    publisher = KafkaEventPublisher(settings.kafka_bootstrap_servers)
    consumer = KafkaConsumer(
        ORDER_TOPIC,
        bootstrap_servers=settings.kafka_bootstrap_servers,
        api_version=(3, 9),                 # same reason as in event_publisher.py
        group_id=group_id,
        key_deserializer=DefaultSerializer(),
        value_deserializer=JsonSerializer(),
        auto_offset_reset="earliest",       # a brand new group starts from the oldest event
        enable_auto_commit=False,           # commit ONLY after the events are handled
    )
    logger.info("%s is listening to %s (Ctrl+C to stop)", group_id, ORDER_TOPIC)
    try:
        while True:
            # Wait up to 1 second for new events: {partition: [records]}
            batches = consumer.poll(timeout_ms=1000)
            for records in batches.values():
                for record in records:
                    # NEW (step 47): continue the trace that came in the event's headers,
                    # so this work appears UNDER the API request that sent the event
                    with tracer.start_as_current_span(
                            f"{group_id} handle {record.value.get('event')}",
                            context=context_from_headers(record.headers),
                            kind=SpanKind.CONSUMER,
                            attributes={"order.number": str(record.key)}):
                        # (step 48: logged INSIDE the span, so the line gets the trace ID)
                        logger.info("%s read %s for %s", group_id, record.value.get("event"),
                                    record.key)
                        handle_with_retry(record.value, handle, publisher, group_id)
            if batches:
                consumer.commit()           # Kafka now knows this group has done these
            if on_idle is not None:
                run_idle_safely(on_idle, group_id)     # CHANGED (#122): never crashes the loop
    except KeyboardInterrupt:
        logger.info("%s stopping", group_id)
    finally:
        consumer.close()                    # leave the group cleanly (no 60 s wait on restart)
