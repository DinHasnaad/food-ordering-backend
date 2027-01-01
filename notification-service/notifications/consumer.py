# consumer.py (notification-service)
# The Kafka CONSUMER inside this service. It runs in a background THREAD next to the API,
# so the whole microservice is ONE program (one container on Docker / Kubernetes).
#   1. read every event on the food-orders topic, in this service's OWN consumer group
#      ("notification-service"), so it gets its own copy of every order event
#   2. handle each event (service.handle_event), trying up to 3 times if it fails
#   3. still failing -> put it on the dead-letter topic with the error, and move on
#   4. commit: tell Kafka "this group has finished these events"
# If this service is stopped, nothing is lost: Kafka keeps the events, and the service
# catches up from where it stopped when it starts again.

import logging
import threading
import time

from kafka import KafkaConsumer, KafkaProducer
from kafka.serializer import DefaultSerializer, JsonSerializer
from opentelemetry import trace
from opentelemetry.trace import SpanKind

from notifications.observability import (DEAD_LETTER_MESSAGES, EVENTS, context_from_headers,
                                         tracer)

logger = logging.getLogger(__name__)

ORDER_TOPIC = "food-orders"                       # the same topic the main API writes to
DEAD_LETTER_TOPIC = "food-orders-dead-letter"
MAX_ATTEMPTS = 3                                  # retry 3 times, then dead letter
WAIT_SECONDS = 1                                  # pause between tries


# Try handle(event) up to 3 times. Returns "saved", "ignored" or "dead_letter".
# Kept apart from Kafka (send_dead_letter is passed in) so a test can check the retry rules.
def handle_with_retry(event: dict, handle, send_dead_letter, group_id: str,
                      wait_seconds: float = WAIT_SECONDS) -> str:
    for attempt in range(1, MAX_ATTEMPTS + 1):
        try:
            result = "saved" if handle(event) else "ignored"
            EVENTS.labels(result).inc()
            return result
        except Exception as error:
            logger.warning("attempt %d of %d failed for %s: %s", attempt, MAX_ATTEMPTS,
                           event.get("order_number"), error)
            trace.get_current_span().record_exception(error, attributes={"attempt": attempt})
            last_error = error
            if attempt < MAX_ATTEMPTS:
                time.sleep(wait_seconds)
    # All 3 tries failed: keep the event (plus why it failed) on the dead-letter topic
    send_dead_letter({**event, "error": str(last_error), "failed_in": group_id})
    EVENTS.labels("dead_letter").inc()
    DEAD_LETTER_MESSAGES.labels(group_id).inc()
    trace.get_current_span().set_status(trace.Status(trace.StatusCode.ERROR, "sent to dead letter"))
    logger.error("sent %s to %s", event.get("order_number"), DEAD_LETTER_TOPIC)
    return "dead_letter"


class OrderEventConsumer:
    def __init__(self, bootstrap_servers: str, group_id: str, handle):
        self.bootstrap_servers = bootstrap_servers
        self.group_id = group_id
        self.handle = handle                       # service.handle_event
        self.stopping = threading.Event()          # set() = please stop
        self.thread = None

    # Start the background thread (called once when the API starts)
    def start(self):
        self.thread = threading.Thread(target=self.run_forever, name="kafka-consumer", daemon=True)
        self.thread.start()

    # Ask the thread to stop and wait for it (called when the API stops)
    def stop(self):
        self.stopping.set()
        if self.thread is not None:
            self.thread.join(timeout=5)

    # Kafka not running yet (e.g. both containers starting at the same time)?
    # Wait 5 seconds and try again, instead of the whole service crashing.
    def run_forever(self):
        while not self.stopping.is_set():
            try:
                self.consume()
            except Exception as error:
                logger.warning("Kafka consumer stopped (%s), trying again in 5 s", error)
                self.stopping.wait(5)

    def consume(self):
        producer = KafkaProducer(bootstrap_servers=self.bootstrap_servers, api_version=(3, 9),
                                 key_serializer=DefaultSerializer(),
                                 value_serializer=JsonSerializer(), max_block_ms=2000)
        consumer = KafkaConsumer(
            ORDER_TOPIC,
            bootstrap_servers=self.bootstrap_servers,
            api_version=(3, 9),                 # without it kafka-python can hang 30 s on start
            group_id=self.group_id,
            key_deserializer=DefaultSerializer(),
            value_deserializer=JsonSerializer(),
            auto_offset_reset="earliest",       # a brand new group starts from the oldest event
            enable_auto_commit=False,           # commit ONLY after the events are handled
        )
        logger.info("%s is listening to %s", self.group_id, ORDER_TOPIC)

        def send_dead_letter(event: dict):
            producer.send(DEAD_LETTER_TOPIC, key=event.get("order_number", "unknown"), value=event)
            producer.flush(timeout=2)

        try:
            while not self.stopping.is_set():
                batches = consumer.poll(timeout_ms=1000)     # wait up to 1 s for new events
                for records in batches.values():
                    for record in records:
                        # Continue the trace that came in the event's headers
                        with tracer.start_as_current_span(
                                f"{self.group_id} handle {record.value.get('event')}",
                                context=context_from_headers(record.headers),
                                kind=SpanKind.CONSUMER,
                                attributes={"order.number": str(record.key)}):
                            logger.info("read %s for %s", record.value.get("event"), record.key)
                            handle_with_retry(record.value, self.handle, send_dead_letter,
                                              self.group_id)
                if batches:
                    consumer.commit()           # Kafka now knows this group has done these
        finally:
            consumer.close()                    # leave the group cleanly
            producer.close(timeout=2)
