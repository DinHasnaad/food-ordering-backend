# test_bell_api.py (notification-service)
# Checks the service's API with a real login token (JWT) and fake repositories.

from datetime import datetime, timedelta, timezone

import jwt
from fastapi.testclient import TestClient

from fakes import PAID, PREPARING, FakeNotificationRepository, FakeTimelineRepository
from notifications.config import settings
from notifications.main import app
from notifications.router import get_notification_service
from notifications.service import NotificationService

client = TestClient(app)


# A login token like the main API makes: user id in "sub", role, and an expiry
def token_for(user_id: int, minutes: int = 15) -> dict:
    payload = {"sub": str(user_id), "role": "customer",
               "exp": datetime.now(timezone.utc) + timedelta(minutes=minutes)}
    token = jwt.encode(payload, settings.jwt_secret_key, algorithm=settings.jwt_algorithm)
    return {"Authorization": f"Bearer {token}"}


# Use fake repositories with two events already read from "Kafka"
def use_fake_service():
    service = NotificationService(FakeNotificationRepository(), FakeTimelineRepository())
    service.handle_event(PAID)
    service.handle_event(PREPARING)
    app.dependency_overrides[get_notification_service] = lambda: service
    return service


# No token, a fake token or an expired token -> 401
def test_login_needed():
    assert client.get("/api/notifications").status_code == 401
    assert client.get("/api/notifications", headers={"Authorization": "Bearer fake"}).status_code == 401
    assert client.get("/api/notifications", headers=token_for(4, minutes=-1)).status_code == 401


# Rule 6: the bell with my token -> my 2 notifications, newest first
def test_bell_with_my_token():
    use_fake_service()
    response = client.get("/api/notifications", headers=token_for(4))
    app.dependency_overrides.clear()
    assert response.status_code == 200
    body = response.json()
    assert body["unread_count"] == 2
    assert body["notifications"][0]["order_id"] == 11


# Rule 7: POST /read -> 204, then the count is 0
def test_mark_read():
    use_fake_service()
    assert client.post("/api/notifications/read", headers=token_for(4)).status_code == 204
    count = client.get("/api/notifications", headers=token_for(4)).json()["unread_count"]
    app.dependency_overrides.clear()
    assert count == 0


# Rule 6: one order's notifications: mine -> 2, someone else's token -> []
def test_order_notifications_are_mine_only():
    use_fake_service()
    mine = client.get("/api/notifications/order/11", headers=token_for(4)).json()
    theirs = client.get("/api/notifications/order/11", headers=token_for(9)).json()
    app.dependency_overrides.clear()
    assert len(mine) == 2
    assert theirs == []


# /metrics works without a login (Prometheus reads it)
def test_metrics_page():
    response = client.get("/metrics")
    assert response.status_code == 200
    assert "snacktrack_notification_events" in response.text
