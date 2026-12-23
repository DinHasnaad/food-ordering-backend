# test_security_headers.py (#12)
# Tests that every response gets the security headers, and HSTS only over https.
# (No database needed: /docs is a page FastAPI makes by itself.)

from fastapi.testclient import TestClient

from app.main import app


# Every response gets nosniff, X-Frame-Options and Referrer-Policy
def test_every_response_has_security_headers():
    response = TestClient(app).get("/docs")
    assert response.headers["X-Content-Type-Options"] == "nosniff"
    assert response.headers["X-Frame-Options"] == "DENY"
    assert response.headers["Referrer-Policy"] == "strict-origin-when-cross-origin"


# Even an error response (404 for a page that doesn't exist) gets them
def test_error_response_has_security_headers():
    response = TestClient(app).get("/no-such-page")
    assert response.status_code == 404
    assert response.headers["X-Content-Type-Options"] == "nosniff"


# Plain http (like localhost): no HSTS
def test_no_hsts_on_http():
    response = TestClient(app, base_url="http://testserver").get("/docs")
    assert "Strict-Transport-Security" not in response.headers


# https: HSTS is sent, for one year
def test_hsts_on_https():
    response = TestClient(app, base_url="https://testserver").get("/docs")
    assert response.headers["Strict-Transport-Security"] == "max-age=31536000; includeSubDomains"
