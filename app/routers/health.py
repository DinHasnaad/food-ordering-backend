# health.py (routes, #105 observability)
# GET /health   -> is the API working, and are PostgreSQL, Kafka, MongoDB and Redis up?
# GET /metrics  -> every metric in the Prometheus text format (Prometheus reads it every 15 s)
# No login on either: they hold no customer data. (On AWS, /metrics would be kept
# inside the private network so only Prometheus can read it.)

from fastapi import APIRouter, Depends, Response
from fastapi.responses import JSONResponse
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest

from app.health import health_report, real_checks

router = APIRouter(tags=["Observability"])


# FastAPI calls this for every /health request; tests replace it with fake checks
def get_health_checks() -> dict:
    return real_checks()


@router.get("/health")
def health(checks: dict = Depends(get_health_checks)):
    status_code, body = health_report(checks)
    return JSONResponse(body, status_code=status_code)


@router.get("/metrics")
def metrics():
    # generate_latest() = all metrics as plain text lines, e.g.
    #   snacktrack_orders_paid_total 3.0
    return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)
