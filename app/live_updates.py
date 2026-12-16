# live_updates.py (#32)
# Lets the order pages update THE MOMENT an order changes, instead of asking every 5 seconds.
#
# How it works:
#   1. When the API starts, a background THREAD reads every NEW event on the food-orders
#      topic in Kafka (order_paid, order_preparing, order_out_for_delivery, order_delivered).
#   2. Every browser that has an order page open keeps ONE connection to
#      GET /api/live/orders (Server-Sent Events, see routers/live.py).
#      Each open connection has its own QUEUE (a waiting line of messages) in this class.
#   3. For each Kafka event, the thread puts the order id into EVERY queue, so every open
#      page hears "order 12 changed". The page then reloads that order with its normal
#      logged-in request (the stream itself carries only the id, never the order details).

import asyncio
import logging
import threading

from kafka import KafkaConsumer
from kafka.serializer import JsonSerializer

from app.event_publisher import ORDER_TOPIC

logger = logging.getLogger(__name__)


class LiveUpdates:
    def __init__(self):
        self.queues: set[asyncio.Queue] = set()   # one queue per open browser connection
        self.loop = None                          # the API's event loop (set in start)
        self.stopping = threading.Event()         # set when the API shuts down

    # Called by GET /api/live/orders when a browser connects: give it its own queue
    def add_listener(self) -> asyncio.Queue:
        queue = asyncio.Queue()
        self.queues.add(queue)
        return queue

    # Called when that browser goes away (page closed): forget its queue
    def remove_listener(self, queue: asyncio.Queue):
        self.queues.discard(queue)

    # Put one order id into EVERY queue.
    # The Kafka thread is NOT the API's event loop, and asyncio queues may only be touched
    # from their own loop, so call_soon_threadsafe hands the work over to the loop safely.
    def tell_everyone(self, order_id: int):
        for queue in list(self.queues):
            self.loop.call_soon_threadsafe(queue.put_nowait, order_id)

    # Start reading Kafka in a background thread (called once, when the API starts).
    # daemon=True: the thread never stops the API from shutting down.
    def start(self, bootstrap_servers: str):
        self.loop = asyncio.get_running_loop()
        thread = threading.Thread(target=self.read_kafka, args=(bootstrap_servers,), daemon=True)
        thread.start()

    def stop(self):
        self.stopping.set()

    # Runs in the background thread until the API stops
    def read_kafka(self, bootstrap_servers: str):
        while not self.stopping.is_set():
            try:
                consumer = KafkaConsumer(
                    ORDER_TOPIC,
                    bootstrap_servers=bootstrap_servers,
                    api_version=(3, 9),                 # same reason as in event_publisher.py
                    # No group_id: this API is NOT a worker like the status mover. It doesn't
                    # share the work or remember a position; it just watches every new event.
                    group_id=None,
                    value_deserializer=JsonSerializer(),
                    auto_offset_reset="latest",         # only events from now on, not old ones
                )
                logger.info("Live updates: listening to %s", ORDER_TOPIC)
                while not self.stopping.is_set():
                    # Wait up to 1 second for new events: {partition: [records]}
                    for records in consumer.poll(timeout_ms=1000).values():
                        for record in records:
                            self.tell_everyone(record.value["order_id"])
                consumer.close()
            except Exception as error:
                # Kafka down: the pages still work (they also reload every 30 s),
                # so log it, wait 5 seconds and try again
                logger.error("Live updates: cannot read Kafka (%s), trying again in 5 s", error)
                self.stopping.wait(5)


# ONE LiveUpdates for the whole API, shared by main.py (start/stop) and routers/live.py
live_updates = LiveUpdates()
