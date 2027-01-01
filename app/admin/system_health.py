# admin/system_health.py (#105 step 44)
# The RULES behind the admin's System health page. It reads the same two things a
# monitoring tool reads, and explains them in plain English:
#   1. the health checks (app/health.py): is each database / Kafka up?
#   2. the metrics (app/metrics.py): requests, errors, response times, orders, payments,
#      plus each Kafka consumer's own metrics page (is it running? any dead letters?)
# For anything that looks wrong it says what customers notice and what to do next.
#
# Everything it needs is GIVEN to it (checks, a way to read a consumer page, the metrics
# registry), so the tests can pass in fakes: "Kafka down", "5 failed payments", ...
#
# Rule 1: every service is listed: green when up; when down it says the impact + the action
# Rule 2: PostgreSQL down is RED (nobody can log in, browse or pay); anything else is AMBER
# Rule 3: a Kafka consumer is "up" when its metrics page answers (it only runs while the
#         consumer program runs); the dead letters are added up from those pages
# Rule 4: error rate 5% or more (after at least 20 requests) -> RED warning
# Rule 5: 3 or more failed payments, and more failed than paid -> AMBER warning
# Rule 6: any dead letter -> AMBER warning (an order event could not be handled)
# Rule 7: an endpoint whose AVERAGE time is over 1 second -> AMBER warning
# Rule 8: overall = the worst level on the page, with a one-sentence headline

import urllib.request
from datetime import datetime, timezone

from prometheus_client import REGISTRY
from prometheus_client.parser import text_string_to_metric_families

from app.admin.schemas import HealthNumbers, HealthWarning, ServiceStatus, SystemHealthOut
from app.metrics import CONSUMER_METRICS_PORTS, STARTED_AT

ERROR_RATE_LIMIT = 5.0          # Rule 4: % of requests
MIN_REQUESTS_FOR_RATE = 20      # Rule 4: too few requests -> one error would look like 50%
FAILED_PAYMENTS_LIMIT = 3       # Rule 5
SLOW_SECONDS = 1.0              # Rule 7

# Rule 1: every service, in the order the page shows them.
# job = what it does; impact / action = only shown when it is down.
SERVICES = [
    {"key": "postgres", "name": "Main database (PostgreSQL)",
     "job": "Keeps users, restaurants, menus, carts, orders and payments.",
     "impact": "Customers cannot log in, browse menus or pay. The whole shop is down.",
     "action": "Start PostgreSQL (Windows: Services > postgresql > Start), then refresh this page."},
    {"key": "kafka", "name": "Order events (Kafka)",
     "job": "Carries 'order paid' to the kitchen status, the bell and the emails.",
     "impact": "Orders still save and payments still work, but live ticks, the bell and "
               "emails stop. Orders stay at Paid.",
     "action": "Start Kafka (docker compose up -d kafka). Waiting events are delivered when it is back."},
    {"key": "mongodb", "name": "Bell and email records (MongoDB)",
     "job": "Keeps the bell messages, each order's timeline and which emails were sent.",
     "impact": "The bell shows nothing new. Orders, payments and the countdown still work.",
     "action": "Start MongoDB (docker compose up -d mongodb)."},
    {"key": "redis", "name": "Reset codes (Redis)",
     "job": "Keeps the 6-digit forgot-password codes for 10 minutes.",
     "impact": "Forgot password does not work. Everything else works.",
     "action": "Start Redis (docker compose up -d redis)."},
    {"key": "status-mover", "name": "Kitchen and rider (status mover)",
     "job": "Moves each paid order to Preparing, Out for delivery and Delivered on time.",
     "impact": "Paid orders do not move to the next step, so the order page looks stuck.",
     "action": "Run python -m consumers.status_mover (or the start script). "
               "It catches up on the orders it missed."},
    # CHANGED (#136): the bell is now its own microservice (port 8001)
    {"key": "notifications", "name": "Bell messages (notification microservice)",
     "job": "Its own service: turns each order change into a bell message.",
     "impact": "No new bell messages and the bell is empty. Orders still move on.",
     "action": "Run docker compose up -d notification-service. "
               "It catches up on the order changes it missed."},
    {"key": "emails", "name": "Order emails (emails consumer)",
     "job": "Sends 'Order confirmed' and 'Delivered' emails.",
     "impact": "Customers get no order emails. Orders still move on.",
     "action": "Run python -m consumers.emails (or the start script). Missed emails are sent when it starts."},
]


# The REAL way to read a consumer's metrics page: the text, or None if nothing answers
def read_consumer_page(port: int) -> str | None:
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/metrics", timeout=1) as response:
            return response.read().decode()
    except Exception:
        return None


# Adds up every sample with this name in Prometheus text (e.g. all dead-letter lines)
def total_in_page(page: str, sample_name: str) -> float:
    total = 0.0
    for family in text_string_to_metric_families(page):
        for sample in family.samples:
            if sample.name == sample_name:
                total += sample.value
    return total


class SystemHealthService:
    def __init__(self, checks: dict, read_consumer=read_consumer_page, registry=REGISTRY,
                 started_at: datetime = STARTED_AT):
        self.checks = checks                    # {"postgres": function -> True/False, ...}
        self.read_consumer = read_consumer      # port -> page text or None
        self.registry = registry                # where this API's own metrics live
        self.started_at = started_at

    def report(self) -> SystemHealthOut:
        services, dead_letters = self.service_statuses()
        numbers = self.numbers(dead_letters)
        warnings = self.warnings(numbers)
        overall, headline = self.overall(services, warnings)
        return SystemHealthOut(overall=overall, headline=headline,
                               checked_at=datetime.now(timezone.utc),
                               services=services, numbers=numbers, warnings=warnings)

    # Rules 1-3: up/down for every service, and the dead letters from the consumer pages
    def service_statuses(self) -> tuple[list[ServiceStatus], int | None]:
        consumer_pages = {key: self.read_consumer(port)
                          for key, port in CONSUMER_METRICS_PORTS.items()}
        statuses = []
        for service in SERVICES:
            key = service["key"]
            if key in consumer_pages:
                up = consumer_pages[key] is not None                       # Rule 3
            else:
                up = bool(self.checks[key]())
            down_level = "red" if key == "postgres" else "amber"           # Rule 2
            statuses.append(ServiceStatus(
                key=key, name=service["name"], up=up, job=service["job"],
                level="green" if up else down_level,
                impact=None if up else service["impact"],
                action=None if up else service["action"]))
        pages = [page for page in consumer_pages.values() if page is not None]
        dead_letters = (int(sum(total_in_page(page, "snacktrack_dead_letter_messages_total")
                                for page in pages)) if pages else None)    # Rule 3
        return statuses, dead_letters

    # Every sample in this API's metrics with this name: [(labels, value), ...]
    def samples(self, sample_name: str) -> list[tuple[dict, float]]:
        found = []
        for family in self.registry.collect():
            for sample in family.samples:
                if sample.name == sample_name:
                    found.append((sample.labels, sample.value))
        return found

    def total(self, sample_name: str) -> int:
        return int(sum(value for _, value in self.samples(sample_name)))

    def numbers(self, dead_letters: int | None) -> HealthNumbers:
        requests = self.samples("snacktrack_http_requests_total")
        total = int(sum(value for _, value in requests))
        server_errors = int(sum(value for labels, value in requests
                                if labels["status"].startswith("5")))
        # Slowest endpoint = highest AVERAGE time (total seconds / number of requests).
        # "unmatched" (unknown pages) is left out: it isn't a real endpoint.
        seconds = {labels["path"]: value
                   for labels, value in self.samples("snacktrack_http_request_seconds_sum")}
        counts = {labels["path"]: value
                  for labels, value in self.samples("snacktrack_http_request_seconds_count")}
        averages = {path: seconds[path] / counts[path]
                    for path in seconds if counts.get(path) and path != "unmatched"}
        slowest = max(averages, key=averages.get) if averages else None
        return HealthNumbers(
            since=self.started_at,
            requests=total,
            server_errors=server_errors,
            error_rate_percent=round(server_errors / total * 100, 1) if total else 0.0,
            slowest_path=slowest,
            slowest_average_seconds=round(averages[slowest], 2) if slowest else None,
            orders_paid=self.total("snacktrack_orders_paid_total"),
            payments_failed=self.total("snacktrack_payments_failed_total"),
            assistant_questions=self.total("snacktrack_assistant_questions_total"),
            dead_letters=dead_letters,
        )

    # Rules 4-7: the numbers that need a look, each with the next step
    def warnings(self, numbers: HealthNumbers) -> list[HealthWarning]:
        warnings = []
        if (numbers.requests >= MIN_REQUESTS_FOR_RATE
                and numbers.error_rate_percent >= ERROR_RATE_LIMIT):           # Rule 4
            warnings.append(HealthWarning(
                level="red", title="Many requests are failing",
                detail=f"{numbers.server_errors} of {numbers.requests} requests "
                       f"({numbers.error_rate_percent}%) ended in a server error (500-599).",
                action="Look in the API window for the error (the lines starting 'Traceback'). "
                       "If a database is down it is also shown above."))
        if (numbers.payments_failed >= FAILED_PAYMENTS_LIMIT
                and numbers.payments_failed > numbers.orders_paid):            # Rule 5
            warnings.append(HealthWarning(
                level="amber", title="Many payments are failing",
                detail=f"{numbers.payments_failed} failed and {numbers.orders_paid} paid "
                       f"since the API started.",
                action="Open the Stripe dashboard (Developers > Logs) to see why cards are "
                       "declined, and check STRIPE_SECRET_KEY in .env is the test key."))
        if numbers.dead_letters:                                                # Rule 6
            warnings.append(HealthWarning(
                level="amber", title="Some order events could not be handled",
                detail=f"{numbers.dead_letters} event(s) failed 3 times and were moved to "
                       f"the dead-letter topic.",
                action="Open Kafka UI (http://localhost:8085) > Topics > food-orders-dead-letter, "
                       "read the 'error' field, fix the cause, then send the event again."))
        if (numbers.slowest_average_seconds is not None
                and numbers.slowest_average_seconds > SLOW_SECONDS):            # Rule 7
            warnings.append(HealthWarning(
                level="amber", title="A page is slow",
                detail=f"{numbers.slowest_path} takes {numbers.slowest_average_seconds} s "
                       f"on average.",
                action="The first request after a start is often slow (it warms up). If it "
                       "stays slow, check the database query (EXPLAIN ANALYZE) or the outside "
                       "service it calls (postcodes.io, OS Places, OpenAI)."))
        return warnings

    # Rule 8: the worst level wins
    def overall(self, services: list[ServiceStatus],
                warnings: list[HealthWarning]) -> tuple[str, str]:
        levels = [s.level for s in services] + [w.level for w in warnings]
        if "red" in levels:
            return "red", "Customers are affected right now. Fix the red items first."
        if "amber" in levels:
            return "amber", "The shop is working, but something needs a look."
        return "green", "Everything is working."
