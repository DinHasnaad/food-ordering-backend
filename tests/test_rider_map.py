# Tests for the live rider map (#128): the route client, RouteService rules and the tile proxy.
# No internet: OpenRouteService, postcodes.io and OS Maps are replaced by small fakes.

from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest
import requests
from fastapi.testclient import TestClient

from app.circuit_breaker import CircuitBreaker
from app.main import app
from app.route_client import OpenRouteServiceClient, RouteServiceError
from app.routers import map_tiles
from app.routers.orders import get_route_service
from app.security import create_access_token
from app.services.route_service import OrderNotFoundError, RouteService

RESTAURANT = (51.5390, -0.1426)       # Camden
CUSTOMER = (51.5412, -0.1468)


# --- Fakes ---

class FakeResponse:
    def __init__(self, status_code=200, body=None, content=b""):
        self.status_code = status_code
        self.body = body
        self.content = content

    def json(self):
        return self.body

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.HTTPError(f"{self.status_code}")


# What ORS sends back: GeoJSON with [lng, lat] points and the distance in metres
ORS_ANSWER = {"features": [{
    "geometry": {"coordinates": [[-0.1426, 51.5390], [-0.1440, 51.5400], [-0.1468, 51.5412]]},
    "properties": {"summary": {"distance": 643.7}},
}]}


def ors_client(response=None, error=None, key="test-key"):
    calls = []

    def fake_post(url, json, headers, timeout):
        calls.append(json)
        if error:
            raise error
        return response

    return OpenRouteServiceClient(key, CircuitBreaker(), http_post=fake_post), calls


class FakePostcodes:
    def __init__(self, found=True):
        self.found = found

    def lookup(self, postcode):
        if not self.found:
            raise Exception("Postcode not found")
        return CUSTOMER[0], CUSTOMER[1], postcode


class FakeOrders:
    def __init__(self, order):
        self.order = order
        self.saves = 0

    def get_by_id(self, order_id):
        return self.order if self.order and self.order.id == order_id else None

    def save_route(self, order, lat, lng, points, source, miles):
        self.saves += 1
        order.delivery_lat, order.delivery_lng = lat, lng
        order.route_points, order.route_source, order.route_miles = points, source, miles
        return order


def make_order(user_id=1):
    now = datetime.now(timezone.utc)
    return SimpleNamespace(
        id=27, user_id=user_id, status="preparing", delivery_postcode="NW1 8AH",
        delivery_miles=0.3, pickup_at=now, estimated_delivery_at=now + timedelta(minutes=5),
        restaurant=SimpleNamespace(latitude=RESTAURANT[0], longitude=RESTAURANT[1],
                                   name="Wrap Rapid"),
        delivery_lat=None, delivery_lng=None, route_points=None, route_source=None,
        route_miles=None)


# --- Route client ---

def test_route_client_turns_geojson_into_lat_lng_points():
    client, calls = ors_client(FakeResponse(200, ORS_ANSWER))
    points, miles = client.cycling_route(RESTAURANT, CUSTOMER)
    assert calls[0] == {"coordinates": [[-0.1426, 51.5390], [-0.1468, 51.5412]]}   # [lng, lat]
    assert points[0] == [51.5390, -0.1426] and len(points) == 3                     # [lat, lng]
    assert miles == 0.4                                                             # 643.7 m


def test_route_client_errors_open_the_circuit():
    client, _ = ors_client(FakeResponse(429))              # free quota used up
    for _ in range(3):
        with pytest.raises(RouteServiceError):
            client.cycling_route(RESTAURANT, CUSTOMER)
    assert client.breaker.state == "OPEN"
    with pytest.raises(RouteServiceError):
        ors_client(error=requests.Timeout())[0].cycling_route(RESTAURANT, CUSTOMER)
    with pytest.raises(RouteServiceError):
        ors_client(key="")[0].cycling_route(RESTAURANT, CUSTOMER)


# --- RouteService rules ---

# Rule 2 + Rule 3 + Rule 5: road route saved with the customer's point
def test_plans_road_route():
    order = make_order()
    client, _ = ors_client(FakeResponse(200, ORS_ANSWER))
    service = RouteService(FakeOrders(order), FakePostcodes(), client)
    assert service.plan_route(27) == "road"
    assert order.route_points[-1] == [51.5412, -0.1468]
    assert (order.delivery_lat, order.route_miles) == (CUSTOMER[0], 0.4)


# Rule 1: a second order_paid (e.g. a retry) does not ask ORS again
def test_plans_only_once():
    order = make_order()
    client, calls = ors_client(FakeResponse(200, ORS_ANSWER))
    repo = FakeOrders(order)
    service = RouteService(repo, FakePostcodes(), client)
    service.plan_route(27)
    service.plan_route(27)
    assert len(calls) == 1 and repo.saves == 1


# Rule 4: ORS down -> straight line, the map still works
def test_falls_back_to_straight_line():
    order = make_order()
    client, _ = ors_client(error=requests.ConnectionError())
    service = RouteService(FakeOrders(order), FakePostcodes(), client)
    assert service.plan_route(27) == "straight"
    assert order.route_points == [list(RESTAURANT), list(CUSTOMER)]
    assert order.route_miles == 0.3                      # the miles worked out at payment


# Rule 2: postcode not found -> no map, nothing saved, no error
def test_unknown_postcode_means_no_map():
    order = make_order()
    repo = FakeOrders(order)
    client, calls = ors_client(FakeResponse(200, ORS_ANSWER))
    assert RouteService(repo, FakePostcodes(found=False), client).plan_route(27) is None
    assert repo.saves == 0 and calls == []


# Rule 6: only the customer who placed the order sees its map
def test_map_only_for_the_owner():
    order = make_order(user_id=1)
    service = RouteService(FakeOrders(order), None, None)
    assert service.map_for(1, 27).route == []            # not planned yet: empty route
    with pytest.raises(OrderNotFoundError):
        service.map_for(2, 27)


def test_map_route_through_the_api():
    order = make_order(user_id=1)
    client, _ = ors_client(FakeResponse(200, ORS_ANSWER))
    service = RouteService(FakeOrders(order), FakePostcodes(), client)
    service.plan_route(27)
    app.dependency_overrides[get_route_service] = lambda: service
    try:
        api = TestClient(app)
        token = {"Authorization": f"Bearer {create_access_token(1, 'customer')}"}
        body = api.get("/api/orders/27/map", headers=token).json()
        assert body["route_source"] == "road"
        assert body["restaurant"]["label"] == "Wrap Rapid"
        assert body["customer"]["label"] == "Your door"
        other = {"Authorization": f"Bearer {create_access_token(2, 'customer')}"}
        assert api.get("/api/orders/27/map", headers=other).status_code == 404   # Rule 6
    finally:
        app.dependency_overrides.clear()


# --- Map tiles (map_tiles.py) ---

# Rule 1: zoom 17+ is OS Premium (costs money) -> never asked for
# Rule 2: no OS key -> 503
def test_tile_rules(monkeypatch):
    api = TestClient(app)
    monkeypatch.setattr(map_tiles.settings, "os_maps_api_key", "test-key")
    assert api.get("/api/map/tiles/17/65536/43581.png").status_code == 404
    assert api.get("/api/map/tiles/6/31/21.png").status_code == 404
    monkeypatch.setattr(map_tiles.settings, "os_maps_api_key", "")
    assert api.get("/api/map/tiles/15/16376/10890.png").status_code == 503


# Rule 3: each tile is fetched from OS once, then served from memory
def test_tile_is_cached(monkeypatch):
    map_tiles.tile_cache.clear()
    asked = []

    def fake_get(url, headers, timeout):
        asked.append(url)
        assert headers == {"key": "test-key"}            # the key goes in a header
        return FakeResponse(200, content=b"PNG")

    monkeypatch.setattr(map_tiles.settings, "os_maps_api_key", "test-key")
    assert map_tiles.fetch_tile(15, 1, 2, http_get=fake_get) == b"PNG"
    assert map_tiles.fetch_tile(15, 1, 2, http_get=fake_get) == b"PNG"
    assert len(asked) == 1 and "Road_3857/15/1/2.png" in asked[0]
    map_tiles.tile_cache.clear()


# Rule 4: OS down -> 503 for that tile
def test_tile_os_down(monkeypatch):
    map_tiles.tile_cache.clear()
    monkeypatch.setattr(map_tiles.settings, "os_maps_api_key", "test-key")

    def broken_fetch(z, x, y):
        raise requests.ConnectionError()

    monkeypatch.setattr(map_tiles, "fetch_tile", broken_fetch)
    assert TestClient(app).get("/api/map/tiles/15/1/2.png").status_code == 503
