# test_loki_logs.py (#105 step 48)
# Tests the logs WITHOUT Loki: log records are kept in memory (InMemoryLogRecordExporter)
# so the test can look at them. Checks the trace ID is on the line, and which lines are kept.

import logging

from opentelemetry.sdk.logs import LoggerProvider
from opentelemetry.sdk.logs.export import InMemoryLogRecordExporter, SimpleLogRecordProcessor

from app import loki_logs, telemetry
from tests import test_telemetry   # noqa: F401  (sets up the in-memory tracer provider)


# A small in-memory "Loki" and a test logger that sends only to it
def make_test_logger(name: str):
    exporter = InMemoryLogRecordExporter()
    provider = LoggerProvider()
    provider.add_log_record_processor(SimpleLogRecordProcessor(exporter))
    test_logger = logging.getLogger(name)
    test_logger.setLevel(logging.INFO)
    test_logger.propagate = False                  # keep the test's lines out of other handlers
    test_logger.handlers = [loki_logs.make_loki_handler(provider)]
    return test_logger, exporter


# Logs are OFF when LOKI_URL is empty (the default, used by the tests)
def test_logs_off_without_loki_url(monkeypatch):
    monkeypatch.setattr(loki_logs.settings, "loki_url", "")
    assert loki_logs.start_logging("snacktrack-api") is False


# A line written while a request (span) is running carries that request's trace ID
def test_log_line_gets_the_trace_id():
    test_logger, exporter = make_test_logger("app.test_trace_id")
    with telemetry.tracer.start_as_current_span("POST /api/orders/1/confirm-payment") as span:
        test_logger.info("Sent order_paid for ST-10001 to food-orders")
        trace_id = span.get_span_context().trace_id
    line = exporter.get_finished_logs()[0]
    assert str(line.log_record.body) == "Sent order_paid for ST-10001 to food-orders"
    assert line.log_record.trace_id == trace_id


# Rule 1: our own code's INFO lines are kept
def test_our_info_lines_are_kept():
    test_logger, exporter = make_test_logger("consumers.test_rule1")
    test_logger.info("status-mover read order_paid for ST-10001")
    assert len(exporter.get_finished_logs()) == 1


# Rule 2: another library's INFO line is dropped, but its WARNING is kept
def test_library_info_dropped_but_warning_kept():
    test_logger, exporter = make_test_logger("kafka.test_rule2")
    test_logger.info("Bootstrapping cluster metadata")
    test_logger.warning("Node 1 connection failed")
    lines = exporter.get_finished_logs()
    assert [str(line.log_record.body) for line in lines] == ["Node 1 connection failed"]


# A timed move (Rule 4 of the status mover: pickup time passed -> Out for delivery) starts
# its OWN trace, so its log lines and the consumers that read its event have a trace ID too
def test_timed_move_starts_its_own_trace():
    from tests.test_order_status import make_order, make_service
    exporter = test_telemetry.exporter
    exporter.clear()
    order = make_order(status="preparing")
    assert make_service(order, minutes_after_paying=12).move_due_orders() == 1
    names = [span.name for span in exporter.get_finished_spans()]
    assert "move ST-10010 to out_for_delivery" in names
