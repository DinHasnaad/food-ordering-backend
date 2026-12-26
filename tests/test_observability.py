# test_observability.py (#105)
# Tests GET /health (with FAKE checks, so no database or Docker is needed),
# GET /metrics, and the business metrics (orders paid, payments failed, dead letters).
#
# Metrics only ever count UP, and they are shared by every test in the run, so each
# test reads the number BEFORE and checks it went up by the right amount.

import pytest
from fastapi.testclient import TestClient
from prometheus_client import REGISTRY

from app.main import app
from app.routers.health import get_health_checks
from app.schemas.cart import CartAdd
from app.services.checkout_service import PaymentFailedError
from consumers.runner import handle_with_retry
from tests.test_checkout import DETAILS, make_service, place_and_pay
from tests.test_order_status import PAID_EVENT, FakePublisher

client = TestClient(app)


# Helper: read one metric's current value (None if it has never been counted -> 0)
def metric(name: str, labels: dict | None = None) -> float:
    return REGISTRY.get_sample_value(name, labels or {}) or 0.0


# Helper: fake checks. down = the names that should say "down".
def fake_checks(*down):
    names = ["postgres", "kafka", "mongodb", "redis"]
    return {name: (lambda working=(name not in down): working) for name in names}


# Undo the fake checks after each test, so other tests see the real ones
@pytest.fixture(autouse=True)
def clear_overrides():
    yield
    app.dependency_overrides.pop(get_health_checks, None)


# Rule 4: everything up -> 200 "ok", and every check is listed
def test_health_all_up():
    app.dependency_overrides[get_health_checks] = lambda: fake_checks()
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "checks": {
        "postgres": "up", "kafka": "up", "mongodb": "up", "redis": "up"}}


# Rule 2: PostgreSQL down -> 503 "down" (nothing works without it)
def test_health_postgres_down_is_503():
    app.dependency_overrides[get_health_checks] = lambda: fake_checks("postgres")
    response = client.get("/health")
    assert response.status_code == 503
    assert response.json()["status"] == "down"
    assert response.json()["checks"]["postgres"] == "down"


# Rule 3: Kafka down -> still 200 but "degraded" (orders still save; live ticks are late)
def test_health_kafka_down_is_degraded():
    app.dependency_overrides[get_health_checks] = lambda: fake_checks("kafka")
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json()["status"] == "degraded"
    assert response.json()["checks"]["kafka"] == "down"


# /metrics: Prometheus text format, counting requests by endpoint and status code
def test_metrics_counts_requests():
    app.dependency_overrides[get_health_checks] = lambda: fake_checks()
    labels = {"method": "GET", "path": "/health", "status": "200"}
    before = metric("snacktrack_http_requests_total", labels)
    client.get("/health")
    response = client.get("/metrics")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/plain")
    assert "snacktrack_http_requests_total" in response.text
    assert "snacktrack_http_request_seconds_bucket" in response.text   # response times
    assert metric("snacktrack_http_requests_total", labels) == before + 1


# The label is the route TEMPLATE ("/api/orders/{order_id}"), not the real id, and
# unknown pages all count as "unmatched" (so Prometheus never gets one series per URL)
def test_metrics_use_route_template_not_ids():
    template = {"method": "GET", "path": "/api/orders/{order_id}", "status": "401"}
    unmatched = {"method": "GET", "path": "unmatched", "status": "404"}
    before_template = metric("snacktrack_http_requests_total", template)
    before_unmatched = metric("snacktrack_http_requests_total", unmatched)
    client.get("/api/orders/17")              # no login -> 401
    client.get("/no-such-page-123")           # -> 404
    assert metric("snacktrack_http_requests_total", template) == before_template + 1
    assert metric("snacktrack_http_requests_total", unmatched) == before_unmatched + 1
    assert "/api/orders/17" not in client.get("/metrics").text


# Business metric: a paid order adds 1 to orders paid
def test_paid_order_counts_orders_paid():
    before = metric("snacktrack_orders_paid_total")
    service, cart = make_service()
    place_and_pay(service, cart)
    assert metric("snacktrack_orders_paid_total") == before + 1


# Business metric: a declined card adds 1 to payments failed (and NOT to orders paid)
def test_declined_card_counts_payments_failed():
    failed_before = metric("snacktrack_payments_failed_total")
    paid_before = metric("snacktrack_orders_paid_total")
    service, cart = make_service()
    cart.add_item(1, CartAdd(menu_item_id=1))
    placed = service.place_order(1, DETAILS)
    service.payment_client.status = "requires_payment_method"      # Stripe: card declined
    with pytest.raises(PaymentFailedError):
        service.confirm_payment(1, placed.id)
    assert metric("snacktrack_payments_failed_total") == failed_before + 1
    assert metric("snacktrack_orders_paid_total") == paid_before


# Business metric: an event that fails 3 times adds 1 to dead letters, for that consumer
def test_dead_letter_is_counted():
    labels = {"consumer": "test-group"}
    before = metric("snacktrack_dead_letter_messages_total", labels)

    def broken(event):
        raise RuntimeError("bad event")

    handle_with_retry(PAID_EVENT, broken, FakePublisher(), "test-group", wait_seconds=0)
    assert metric("snacktrack_dead_letter_messages_total", labels) == before + 1
