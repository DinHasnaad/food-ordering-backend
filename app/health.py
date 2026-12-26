# health.py (#105 observability)
# The checks behind GET /health: "is the API alive, and can it reach what it needs?"
# Each check tries ONE quick thing and returns True (working) or False (not working).
# Every check gives up after about 1 second, so /health always answers fast, even
# when something is down (a health check that hangs is worse than no health check).
#
# Used by: us (open it in the browser), Grafana/Prometheus, and later Kubernetes on EKS
# (a "readiness probe" calls /health and only sends customers to a pod that answers 200).

import socket

from pymongo import MongoClient
from sqlalchemy import text

from app.config import settings
from app.database import engine
from app.redis_client import get_redis

TIMEOUT_SECONDS = 1


# PostgreSQL: run the smallest query there is. This is the ONLY check that makes
# /health answer 503, because without PostgreSQL nobody can log in, browse or pay.
def check_postgres() -> bool:
    try:
        with engine.connect() as connection:
            connection.execute(text("SELECT 1"))
        return True
    except Exception:
        return False


# Kafka: can we open a network connection to the broker (host:port)?
# Enough to know it is running; much faster than asking Kafka for its topics.
def check_kafka() -> bool:
    try:
        first_server = settings.kafka_bootstrap_servers.split(",")[0].strip()
        host, port = first_server.rsplit(":", 1)
        with socket.create_connection((host, int(port)), timeout=TIMEOUT_SECONDS):
            return True
    except Exception:
        return False


# MongoDB: "ping" is MongoDB's own are-you-there command
def check_mongodb() -> bool:
    try:
        client = MongoClient(settings.mongo_url, serverSelectionTimeoutMS=TIMEOUT_SECONDS * 1000)
        try:
            client.admin.command("ping")
        finally:
            client.close()
        return True
    except Exception:
        return False


# Redis: PING -> PONG (forgot-password codes live here)
def check_redis() -> bool:
    try:
        return bool(get_redis().ping())
    except Exception:
        return False


# All the checks, by name. The router gets them through a dependency, so a test can
# swap in fakes ("postgres down") without stopping a real database.
def real_checks() -> dict:
    return {
        "postgres": check_postgres,
        "kafka": check_kafka,
        "mongodb": check_mongodb,
        "redis": check_redis,
    }


# Rules for the answer:
#   Rule 1: every check is run and reported as "up" or "down"
#   Rule 2: PostgreSQL down -> status "down" and HTTP 503 (the app can't work)
#   Rule 3: anything else down -> status "degraded" but still 200: the shop still
#           works (orders are saved; live ticks, the bell or emails are late)
#   Rule 4: everything up -> status "ok", 200
def health_report(checks: dict) -> tuple[int, dict]:
    results = {name: ("up" if check() else "down") for name, check in checks.items()}
    if results.get("postgres") == "down":
        return 503, {"status": "down", "checks": results}
    if "down" in results.values():
        return 200, {"status": "degraded", "checks": results}
    return 200, {"status": "ok", "checks": results}
