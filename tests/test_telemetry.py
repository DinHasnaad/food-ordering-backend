# test_telemetry.py (#105 step 47)
# Tests the traces WITHOUT Tempo: spans are kept in memory (InMemorySpanExporter) so the
# test can look at them. Checks the trace ID really travels in the Kafka headers, and that
# SQL queries become spans.

from opentelemetry import trace
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
from sqlalchemy import create_engine, text

from app import telemetry
from app.event_publisher import KafkaEventPublisher

# One in-memory "Tempo" for this test file. (The real app sets its provider in start_tracing.)
exporter = InMemorySpanExporter()
provider = TracerProvider()
provider.add_span_processor(SimpleSpanProcessor(exporter))
trace.set_tracer_provider(provider)


# A fake Kafka producer: remembers what it was asked to send, including the headers
class FakeProducer:
    def __init__(self):
        self.sent = []

    def send(self, topic, key, value, headers):
        self.sent.append({"topic": topic, "key": key, "value": value, "headers": headers})

    def flush(self, timeout):
        pass


# Tracing is OFF when OTEL_EXPORTER_OTLP_ENDPOINT is empty (the default, used by the tests)
def test_tracing_off_without_endpoint(monkeypatch):
    monkeypatch.setattr(telemetry.settings, "otel_exporter_otlp_endpoint", "")
    assert telemetry.start_tracing("snacktrack-api") is False


# The trace ID goes into the "traceparent" header and comes back out the same
def test_trace_id_survives_the_trip_through_headers():
    with telemetry.tracer.start_as_current_span("POST /api/orders/1/confirm-payment") as span:
        headers = telemetry.trace_headers()
        sent_trace_id = span.get_span_context().trace_id
    assert headers[0][0] == "traceparent"
    received = trace.get_current_span(telemetry.context_from_headers(headers))
    assert received.get_span_context().trace_id == sent_trace_id


# No headers (e.g. an old event from before tracing) -> no parent, nothing crashes
def test_event_without_headers_starts_a_new_trace():
    context = telemetry.context_from_headers(None)
    assert not trace.get_current_span(context).get_span_context().is_valid


# Publishing an event: a "publish order_paid" span, and the event carries the trace ID
def test_publisher_sends_trace_header_and_makes_span():
    exporter.clear()
    publisher = KafkaEventPublisher("localhost:9092")
    publisher.producer = FakeProducer()
    with telemetry.tracer.start_as_current_span("confirm-payment") as parent:
        assert publisher.publish("ST-10001", {"event": "order_paid"}) is True
        trace_id = parent.get_span_context().trace_id
    sent = publisher.producer.sent[0]
    assert sent["headers"][0][0] == "traceparent"
    assert format(trace_id, "032x") in sent["headers"][0][1].decode()   # same trace ID
    names = [s.name for s in exporter.get_finished_spans()]
    assert "publish order_paid to food-orders" in names


# Every SQL query becomes a span named after its first word, with the SQL text only
def test_sql_queries_become_spans():
    exporter.clear()
    engine = create_engine("sqlite://")               # a small in-memory database
    telemetry.trace_sql_queries(engine)
    with telemetry.tracer.start_as_current_span("GET /api/restaurants"):
        with engine.connect() as connection:
            connection.execute(text("SELECT 1"))
    spans = [s for s in exporter.get_finished_spans() if s.name == "SELECT"]
    assert spans and spans[0].attributes["db.statement"] == "SELECT 1"


# A query that is not part of a request or event (e.g. the status mover's regular
# "any orders due?" check) gets NO span, so Tempo is not filled with tiny traces
def test_query_outside_a_request_is_not_traced():
    exporter.clear()
    engine = create_engine("sqlite://")
    telemetry.trace_sql_queries(engine)
    with engine.connect() as connection:
        connection.execute(text("SELECT 1"))
    assert exporter.get_finished_spans() == ()


# 3 tries, then the dead-letter topic (runner.py): the failed tries are recorded on the
# consumer's span, and the span is marked as an ERROR so Tempo shows it in red
def test_dead_letter_marks_the_span_as_failed():
    from consumers.runner import handle_with_retry
    exporter.clear()

    def always_fails(event):
        raise RuntimeError("email server down")

    publisher = KafkaEventPublisher("localhost:9092")
    publisher.producer = FakeProducer()
    with telemetry.tracer.start_as_current_span("emails handle order_paid"):
        assert handle_with_retry({"event": "order_paid", "order_number": "ST-10001"},
                                 always_fails, publisher, "emails", wait_seconds=0) is False
    span = [s for s in exporter.get_finished_spans() if s.name == "emails handle order_paid"][0]
    assert span.status.status_code.name == "ERROR"
    assert len([e for e in span.events if e.name == "exception"]) == 3
    assert publisher.producer.sent[0]["topic"] == "food-orders-dead-letter"
