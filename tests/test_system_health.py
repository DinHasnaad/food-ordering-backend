# test_system_health.py (#105 step 44)
# Tests the rules of the admin's System health page with FAKES: fake health checks,
# fake consumer pages and a fresh metrics registry (so the numbers are exactly what each
# test puts in, not what other tests counted). No database, Kafka or Docker needed.

import pytest
from fastapi.testclient import TestClient
from prometheus_client import CollectorRegistry, Counter, Histogram

from app.admin.router import get_system_health_service
from app.admin.system_health import SystemHealthService
from app.main import app
from tests.test_admin_settings import headers

# A consumer page that says "running, no dead letters" / "running, 2 dead letters"
CONSUMER_OK = "snacktrack_dead_letter_messages_total{consumer=\"x\"} 0.0\n"
CONSUMER_2_DEAD = "snacktrack_dead_letter_messages_total{consumer=\"x\"} 2.0\n"


# Helper: fake checks. down = the names that should be down.
def fake_checks(*down):
    return {name: (lambda working=(name not in down): working)
            for name in ["postgres", "kafka", "mongodb", "redis"]}


# Helper: a fresh registry with the same metric names as app/metrics.py, filled in by the test
class FakeMetrics:
    def __init__(self):
        self.registry = CollectorRegistry()
        self.requests = Counter("snacktrack_http_requests", "x", ["method", "path", "status"],
                                registry=self.registry)
        self.seconds = Histogram("snacktrack_http_request_seconds", "x", ["method", "path"],
                                 registry=self.registry)
        self.paid = Counter("snacktrack_orders_paid", "x", registry=self.registry)
        self.failed = Counter("snacktrack_payments_failed", "x", registry=self.registry)
        self.questions = Counter("snacktrack_assistant_questions", "x", ["endpoint"],
                                 registry=self.registry)

    # n requests to one path with one status, each taking `seconds`
    def add_requests(self, n, path="/api/restaurants", status="200", seconds=0.05):
        for _ in range(n):
            self.requests.labels("GET", path, status).inc()
            self.seconds.labels("GET", path).observe(seconds)


def make_service(down=(), consumer_page=CONSUMER_OK, metrics=None):
    metrics = metrics or FakeMetrics()
    return SystemHealthService(fake_checks(*down), read_consumer=lambda port: consumer_page,
                               registry=metrics.registry)


def levels(report):
    return {service.key: service.level for service in report.services}


# Rule 1 + Rule 8: everything up -> every card green, no warnings, overall green
def test_everything_up_is_green():
    report = make_service().report()
    assert set(levels(report).values()) == {"green"}
    assert len(report.services) == 7                  # 4 databases/brokers + 3 consumers
    assert report.warnings == []
    assert report.overall == "green"
    assert all(service.impact is None for service in report.services)


# Rule 2: PostgreSQL down is RED with what customers notice and what to do
def test_postgres_down_is_red():
    report = make_service(down=["postgres"]).report()
    postgres = report.services[0]
    assert postgres.level == "red"
    assert "cannot log in" in postgres.impact
    assert postgres.action
    assert report.overall == "red"


# Rule 2: Kafka down is AMBER (orders still save), overall amber
def test_kafka_down_is_amber():
    report = make_service(down=["kafka"]).report()
    assert levels(report)["kafka"] == "amber"
    assert report.overall == "amber"


# Rule 3: consumer pages not answering -> all 3 consumers amber, dead letters unknown (None)
def test_consumers_not_running():
    report = make_service(consumer_page=None).report()
    for key in ("status-mover", "notifications", "emails"):
        assert levels(report)[key] == "amber"
    assert report.numbers.dead_letters is None


# Rule 4: 2 server errors in 20 requests = 10% -> RED warning
def test_high_error_rate_is_red():
    metrics = FakeMetrics()
    metrics.add_requests(18)
    metrics.add_requests(2, status="500")
    report = make_service(metrics=metrics).report()
    assert report.numbers.error_rate_percent == 10.0
    assert report.warnings[0].level == "red"
    assert report.overall == "red"


# Rule 4: 4xx (e.g. 401 not logged in) are NOT server errors, and too few requests -> no warning
def test_client_errors_and_few_requests_give_no_warning():
    metrics = FakeMetrics()
    metrics.add_requests(30, status="401")
    metrics.add_requests(1, status="500")              # 1 of 31 = 3.2%, under 5%
    report = make_service(metrics=metrics).report()
    assert report.numbers.server_errors == 1
    assert report.warnings == []


# Rule 5: 3 failed payments and 1 paid -> AMBER "Many payments are failing"
def test_failed_payments_warning():
    metrics = FakeMetrics()
    metrics.failed.inc(3)
    metrics.paid.inc(1)
    report = make_service(metrics=metrics).report()
    assert [w.title for w in report.warnings] == ["Many payments are failing"]
    assert "Stripe" in report.warnings[0].action


# Rule 6: dead letters are added up from the consumer pages (3 pages x 2) -> AMBER warning
def test_dead_letters_warning():
    report = make_service(consumer_page=CONSUMER_2_DEAD).report()
    assert report.numbers.dead_letters == 6
    assert report.warnings[0].title == "Some order events could not be handled"
    assert "food-orders-dead-letter" in report.warnings[0].action


# Rule 7: the slowest AVERAGE endpoint, warned about over 1 second; "unmatched" never counts
def test_slow_endpoint_warning():
    metrics = FakeMetrics()
    metrics.add_requests(2, path="/api/restaurants", seconds=1.5)
    metrics.add_requests(1, path="/health", seconds=0.1)
    metrics.add_requests(1, path="unmatched", seconds=9)
    report = make_service(metrics=metrics).report()
    assert report.numbers.slowest_path == "/api/restaurants"
    assert report.numbers.slowest_average_seconds == 1.5
    assert report.warnings[0].title == "A page is slow"


# The route: admins only (customer/owner 403, no login 401); the admin gets the report
@pytest.fixture
def client():
    app.dependency_overrides[get_system_health_service] = lambda: make_service(down=["redis"])
    yield TestClient(app)
    app.dependency_overrides.clear()


def test_system_health_route(client):
    assert client.get("/api/admin/system-health").status_code == 401
    for role in ("customer", "restaurant_owner"):
        assert client.get("/api/admin/system-health", headers=headers(role)).status_code == 403
    response = client.get("/api/admin/system-health", headers=headers("admin"))
    assert response.status_code == 200
    body = response.json()
    assert body["overall"] == "amber"
    redis = [s for s in body["services"] if s["key"] == "redis"][0]
    assert redis["up"] is False and redis["action"].startswith("Start Redis")
