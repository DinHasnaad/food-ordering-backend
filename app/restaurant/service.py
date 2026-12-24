# restaurant/service.py (#44)
# The RULES for restaurant owners managing THEIR OWN restaurants.
# It is GIVEN the restaurant repository and the postcode client (fakes in the tests).

from app.models.restaurant import PENDING, REJECTED, REMOVED, Restaurant
from app.postcode_client import PostcodeNotFoundError, PostcodeServiceDownError
from app.restaurant.schemas import RestaurantIn


class NotYourRestaurantError(Exception):     # another owner's restaurant -> 403
    pass


class OwnerRestaurantNotFoundError(Exception):   # no such restaurant (or removed) -> 404
    pass


class BadPostcodeError(Exception):           # postcode not found -> 400
    pass


class PostcodeLookupDownError(Exception):    # postcodes.io not answering -> 503
    pass


class OwnerService:
    def __init__(self, restaurant_repo, postcode_client):
        self.restaurant_repo = restaurant_repo
        self.postcode_client = postcode_client

    # Rule 1: an owner only ever sees THEIR OWN restaurants (never removed ones)
    def my_restaurants(self, owner_id: int):
        return self.restaurant_repo.list_by_owner(owner_id)

    # Rule 2: the postcode decides where the restaurant is on the map (latitude/longitude),
    # used for "0.8 mi away" and the delivery radius. Unknown postcode -> 400.
    def _locate(self, postcode: str) -> tuple[float, float, str]:
        try:
            latitude, longitude, tidy = self.postcode_client.lookup(postcode.replace(" ", ""))
        except PostcodeNotFoundError:
            raise BadPostcodeError("We couldn't find that postcode")
        except PostcodeServiceDownError:
            raise PostcodeLookupDownError("Postcode lookup is not working right now. Please try again.")
        return latitude, longitude, tidy

    # Rule 3: a NEW restaurant always starts as "pending" (customers can't see it yet),
    #         and belongs to the owner who added it. One owner can add several (branches).
    def add_restaurant(self, owner_id: int, data: RestaurantIn) -> Restaurant:
        latitude, longitude, tidy_postcode = self._locate(data.postcode)
        restaurant = Restaurant(
            name=data.name.strip(), cuisine=data.cuisine.strip(), description=data.description,
            address_line=data.address_line.strip(), postcode=tidy_postcode,
            latitude=latitude, longitude=longitude,
            opening_hours=data.opening_hours, delivery_radius_miles=data.delivery_radius_miles,
            owner_id=owner_id,
            status=PENDING,                 # never live without an admin
        )
        return self.restaurant_repo.add(restaurant)

    # Rule 4: the restaurant must exist and belong to this owner
    #         (missing or removed -> 404, someone else's -> 403)
    def _own(self, owner_id: int, restaurant_id: int) -> Restaurant:
        restaurant = self.restaurant_repo.get_by_id(restaurant_id)
        if restaurant is None or restaurant.status == REMOVED:
            raise OwnerRestaurantNotFoundError("Restaurant not found")
        if restaurant.owner_id != owner_id:
            raise NotYourRestaurantError("This is not your restaurant")
        return restaurant

    # Rule 5: ANY change sends the restaurant back to "pending" for the admin to check again,
    #         so nothing unsuitable can go live by editing an approved restaurant.
    #         The old rejection reason is cleared (the admin gives a new one if needed).
    def edit_restaurant(self, owner_id: int, restaurant_id: int, data: RestaurantIn) -> Restaurant:
        restaurant = self._own(owner_id, restaurant_id)
        if data.postcode.replace(" ", "").upper() != restaurant.postcode.replace(" ", "").upper():
            restaurant.latitude, restaurant.longitude, restaurant.postcode = self._locate(data.postcode)
        restaurant.name = data.name.strip()
        restaurant.cuisine = data.cuisine.strip()
        restaurant.description = data.description
        restaurant.address_line = data.address_line.strip()
        restaurant.opening_hours = data.opening_hours
        restaurant.delivery_radius_miles = data.delivery_radius_miles
        restaurant.status = PENDING
        restaurant.rejection_reason = None
        return self.restaurant_repo.update(restaurant)

    # Rule 6: "remove" = status "removed", NOT a real DELETE: old orders still point to this
    #         restaurant (foreign key), and their receipts must keep working.
    def remove_restaurant(self, owner_id: int, restaurant_id: int):
        restaurant = self._own(owner_id, restaurant_id)
        restaurant.status = REMOVED
        self.restaurant_repo.update(restaurant)


