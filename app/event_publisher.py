# event_publisher.py (#77)
# Sends EVENTS (small JSON messages saying "this happened") to Kafka.
# Checkout uses it to say "order paid"; consumers (part 2: status mover, notifications)
# read those events and do their work SEPARATELY, so checkout never waits for them.
#
# The most important rule here: sending an event must NEVER break a payment.
# If Kafka is down, we log the problem and carry on (the money is already taken).

import logging

from kafka import KafkaProducer
from kafka.serializer import DefaultSerializer, JsonSerializer
from opentelemetry.trace import SpanKind

from app.telemetry import trace_headers, tracer      # NEW (#105 step 47)

logger = logging.getLogger(__name__)

# The topic (a named stream of messages) that all order events go to
ORDER_TOPIC = "food-orders"
# NEW (part 2): where a consumer puts an event it could not handle after 3 tries
DEAD_LETTER_TOPIC = "food-orders-dead-letter"


class KafkaEventPublisher:
    # bootstrap_servers = where Kafka is, e.g. "localhost:9092" (from .env)
    def __init__(self, bootstrap_servers: str):
        self.bootstrap_servers = bootstrap_servers
        self.producer = None   # made the first time we send (see get_producer)

    # Make the KafkaProducer only when we first need it, and keep it for next time.
    # (Making it connects to Kafka; doing that when the app starts would stop the whole
    # app from starting whenever Kafka is down.)
    def get_producer(self) -> KafkaProducer:
        if self.producer is None:
            self.producer = KafkaProducer(
                bootstrap_servers=self.bootstrap_servers,
                # Tell it the Kafka version up front. Without this, making the producer
                # first ASKS Kafka its version, and if Kafka is down that waits 30 seconds,
                # so the customer would wait 30 s for "Order confirmed".
                api_version=(3, 9),
                # key and value are turned into bytes: the key is plain text (DefaultSerializer),
                # the value is a dict turned into JSON text (JsonSerializer)
                key_serializer=DefaultSerializer(),
                value_serializer=JsonSerializer(),
                acks="all",                    # Kafka confirms only once the event is safely saved
                retries=3,                     # the producer itself tries again 3 times
                max_block_ms=2000,             # never wait more than 2 s for Kafka (Kafka down)
                request_timeout_ms=5000,
                reconnect_backoff_max_ms=1000, # try reconnecting at least once a second
            )
        return self.producer

    # Send one event. key = the order number, so all events for ONE order go to the
    # same partition and are read IN ORDER (paid before preparing before delivered).
    # Returns True if it was handed to Kafka, False if Kafka could not be reached.
    def publish(self, key: str, event: dict, topic: str = ORDER_TOPIC) -> bool:
        try:
            # send() does not wait for the reply; flush(timeout) waits at most 2 s,
            # so the customer gets the "Order confirmed" page quickly either way
            # NEW (step 47): a span "publish order_paid", and the trace ID goes with the event
            # in a Kafka header, so the consumer can continue the SAME trace
            # The span name has the topic too, e.g. "publish order_paid to food-orders-dead-letter"
            with tracer.start_as_current_span(f"publish {event.get('event')} to {topic}",
                                              kind=SpanKind.PRODUCER,
                                              attributes={"messaging.destination.name": topic,
                                                          "order.number": key}):
                self.get_producer().send(topic, key=key, value=event, headers=trace_headers())
                self.get_producer().flush(timeout=2)
            logger.info("Sent %s for %s to %s", event.get("event"), key, topic)
            return True
        except Exception as error:
            # Kafka down or slow: log it, but DON'T raise, so the payment still succeeds.
            # (The event stays in the producer's memory and is often still delivered once
            # Kafka is back - I saw this when testing. If the app restarts first, it's lost.)
            logger.error("Could not send %s for %s to Kafka: %s", event.get("event"), key, error)
            return False
