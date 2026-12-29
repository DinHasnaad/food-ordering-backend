# route_service.py (#128 live rider map)
# Plans the rider's route ONCE per order and gives the order page what it needs to draw
# the map: where the restaurant is, where the customer is, and the route between them.
#
# Who calls it:
#   plan_route()  - the status mover (Kafka consumer), when it reads "order_paid".
#                   So the payment itself never waits for the route service.
#   map_for()     - GET /api/orders/{id}/map, when the order page opens or updates.
#
# The rider is SIMULATED: the order page moves the rider along the route by the clock
# (pickup time -> delivery time). A real rider app would send GPS points instead.
#
# Business rules:
#   Rule 1: plan the route only once per order (a second order_paid, e.g. a retry, does nothing)
#   Rule 2: the customer's point comes from the delivery postcode (postcodes.io).
#           Postcode not found or postcodes.io down -> no map for this order (nothing else breaks)
#   Rule 3: the route is the shortest CYCLING route along real streets (OpenRouteService)
#   Rule 4: route service down, out of quota or no key -> a straight line instead
#           (the map still works; route_source says "straight")
#   Rule 5: the customer's point, the route, its source and its miles are saved together
#   Rule 6: only the customer who placed the order can see its map (anyone else -> 404)

import logging
from datetime import datetime, timezone

from app.models.order import order_number
from app.route_client import RouteServiceError
from app.schemas.order import MapPoint, OrderMapOut

logger = logging.getLogger(__name__)


class OrderNotFoundError(Exception):
    pass


class RouteService:
    # order_repo = OrderRepository, postcode_client = PostcodeClient,
    # route_client = OpenRouteServiceClient (fakes in the tests)
    def __init__(self, order_repo, postcode_client, route_client):
        self.order_repo = order_repo
        self.postcode_client = postcode_client
        self.route_client = route_client

    # Returns the route source ("road" / "straight"), or None if no route could be planned
    def plan_route(self, order_id: int) -> str | None:
        order = self.order_repo.get_by_id(order_id)
        if order is None:
            return None
        # Rule 1: already planned
        if order.route_source is not None:
            return order.route_source
        # Rule 2: where the customer is
        try:
            lat, lng, _ = self.postcode_client.lookup(order.delivery_postcode.replace(" ", ""))
        except Exception as error:
            logger.warning("No map for %s: postcode lookup failed (%s)",
                           order_number(order.id), error)
            return None
        restaurant = (order.restaurant.latitude, order.restaurant.longitude)
        # Rule 3: shortest cycling route along real streets
        try:
            points, miles = self.route_client.cycling_route(restaurant, (lat, lng))
            source = "road"
        except RouteServiceError as error:
            # Rule 4: straight line from the restaurant to the customer
            logger.warning("Straight-line route for %s: %s", order_number(order.id), error)
            points = [list(restaurant), [lat, lng]]
            # the "as the crow flies" miles from payment, rounded like the road miles
            miles = round(order.delivery_miles, 2) if order.delivery_miles is not None else None
            source = "straight"
        # Rule 5: save everything together (one commit)
        self.order_repo.save_route(order, lat, lng, points, source, miles)
        logger.info("Planned %s route for %s (%s mi)", source, order_number(order.id), miles)
        return source

    # What the order page needs to draw the map
    def map_for(self, user_id: int, order_id: int) -> OrderMapOut:
        order = self.order_repo.get_by_id(order_id)
        # Rule 6: someone else's order (or no such order) -> 404
        if order is None or order.user_id != user_id:
            raise OrderNotFoundError("Order not found")
        restaurant = order.restaurant
        customer = None
        if order.delivery_lat is not None:
            customer = MapPoint(lat=order.delivery_lat, lng=order.delivery_lng,
                                label="Your door")
        return OrderMapOut(
            order_id=order.id,
            status=order.status,
            restaurant=MapPoint(lat=restaurant.latitude, lng=restaurant.longitude,
                                label=restaurant.name),
            customer=customer,
            route=order.route_points or [],
            route_source=order.route_source,
            route_miles=order.route_miles,
            pickup_at=order.pickup_at,
            estimated_delivery_at=order.estimated_delivery_at,
            server_time=datetime.now(timezone.utc),
        )
