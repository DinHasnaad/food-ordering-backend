# test_cors.py
# Tests the CORS rule (#12): only our own frontend may call the API from a browser.
# A browser sends an "Origin" header saying which website the page came from;
# the API answers with "access-control-allow-origin" ONLY for allowed websites.
# (No database needed: /docs is a page FastAPI makes by itself.)

from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


# Our React site (the default in FRONTEND_ORIGINS) gets the CORS header
def test_allowed_origin_gets_cors_header():
    response = client.get("/docs", headers={"Origin": "http://localhost:5173"})
    assert response.headers.get("access-control-allow-origin") == "http://localhost:5173"


# Any other website does NOT get it, so the browser blocks the answer
def test_other_origin_gets_no_cors_header():
    response = client.get("/docs", headers={"Origin": "http://evil.example.com"})
    assert "access-control-allow-origin" not in response.headers
