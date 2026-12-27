# test_resilience.py (#122)
# PostgreSQL can't be reached -> the API answers a friendly 503, not a raw 500.
# The first test uses a REAL connection attempt to a port where nothing is listening
# (so it checks the actual pg8000 error), without stopping the real database.

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import URL, create_engine
from sqlalchemy.exc import IntegrityError, OperationalError
from sqlalchemy.orm import sessionmaker

from app.database import engine, get_db
from app.database_errors import DATABASE_DOWN_MESSAGE
from app.main import app
from app.routers.restaurants import get_restaurant_service

# raise_server_exceptions=False: an unhandled error becomes a 500 response (like the real
# server) instead of failing the test, so we can check the status code
client = TestClient(app, raise_server_exceptions=False)


@pytest.fixture(autouse=True)
def clear_overrides():
    yield
    app.dependency_overrides.clear()


# A database session that points at a port nothing listens on = "PostgreSQL is down"
def broken_db():
    dead_engine = create_engine(URL.create("postgresql+pg8000", username="x", password="x",
                                           host="127.0.0.1", port=1, database="x"))
    db = sessionmaker(bind=dead_engine)()
    try:
        yield db
    finally:
        db.close()


# A restaurant service that fails the way SQLAlchemy does when the server drops the connection
class ServiceWithLostConnection:
    def list_restaurants(self, *args, **kwargs):
        raise OperationalError("SELECT ...", {}, Exception("server closed the connection"))


# PostgreSQL down (real connection attempt) -> 503 with the friendly message
def test_database_down_gives_friendly_503():
    app.dependency_overrides[get_db] = broken_db
    response = client.get("/api/restaurants")
    assert response.status_code == 503
    assert response.json() == {"detail": DATABASE_DOWN_MESSAGE}


# The connection is lost in the middle of a request -> also 503
def test_lost_connection_gives_503():
    app.dependency_overrides[get_restaurant_service] = lambda: ServiceWithLostConnection()
    response = client.get("/api/restaurants")
    assert response.status_code == 503
    assert response.json()["detail"] == DATABASE_DOWN_MESSAGE


# A data error (e.g. duplicate value) is NOT an outage: it must not be hidden behind a 503
def test_data_error_is_not_turned_into_503():
    class ServiceWithDuplicate:
        def list_restaurants(self, *args, **kwargs):
            raise IntegrityError("INSERT ...", {}, Exception("duplicate key"))

    app.dependency_overrides[get_restaurant_service] = lambda: ServiceWithDuplicate()
    assert client.get("/api/restaurants").status_code == 500


# pool_pre_ping is on: every pooled connection is checked before use, so the app
# reconnects by itself after PostgreSQL restarts
def test_engine_checks_connections_before_use():
    assert engine.pool._pre_ping is True


# Consumer runner: the idle work failing (e.g. PostgreSQL down) does NOT stop the consumer;
# it returns False and the loop simply tries again next time
def test_consumer_idle_work_failure_does_not_crash():
    from consumers.runner import run_idle_safely

    def database_down():
        raise OperationalError("SELECT ...", {}, Exception("connection refused"))

    assert run_idle_safely(database_down, "status-mover") is False
    assert run_idle_safely(lambda: None, "status-mover") is True
