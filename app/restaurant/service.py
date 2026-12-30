# restaurant/service.py (#44, #45, #46)
# The RULES for restaurant owners managing THEIR OWN restaurants (Rules 1-6), their dishes (Rules 7-12)
# and the restaurant photo (Rules 13-14).
# NEW (owner orders): and READ-ONLY views of the orders for their restaurants (Rules 15-17).
# The kitchen is still simulated: the status mover moves every order along by the clock, so
# the owner watches the orders arrive and move; they don't press any buttons.
# It is GIVEN the restaurant repository, the postcode client, the photo storage and the order
# repository (fakes in the tests).

from datetime import datetime, timezone          # NEW (owner orders)

from app.models.menu_item import MenuItem      # NEW (#45)
from app.models.order import order_number      # NEW (owner orders)
from app.opening_hours import uk_now           # NEW (owner orders): UK time, summer time included
from app.models.restaurant import PENDING, REJECTED, REMOVED, Restaurant
from app.photo_storage import PhotoStorageError
from app.postcode_client import PostcodeNotFoundError, PostcodeServiceDownError
from app.restaurant.schemas import DishIn, OwnerOrderItemOut, OwnerOrderOut, OwnerOrdersOut, RestaurantIn


class NotYourRestaurantError(Exception):     # another owner's restaurant -> 403
    pass


class OwnerRestaurantNotFoundError(Exception):   # no such restaurant (or removed) -> 404
    pass


class BadPostcodeError(Exception):           # postcode not found -> 400
    pass


class PostcodeLookupDownError(Exception):    # postcodes.io not answering -> 503
    pass


class DishNotFoundError(Exception):          # NEW (#45): no such dish in this restaurant (or removed) -> 404
    pass


class PhotosOffError(Exception):             # NEW (#46): no S3 bucket set in .env -> 503
    pass


class BadPhotoError(Exception):              # NEW (#46): a key that isn't this restaurant's, or not uploaded -> 400
    pass


class OwnerService:
    # NEW (#46): photo_storage = PhotoStorage (S3), or None when photos are turned off
    # NEW (owner orders): order_repo = OrderRepository (only needed for the Orders tab)
    def __init__(self, restaurant_repo, postcode_client, photo_storage=None, order_repo=None):
        self.restaurant_repo = restaurant_repo
        self.postcode_client = postcode_client
        self.photo_storage = photo_storage
        self.order_repo = order_repo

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



    # ---------- NEW (#45): dishes ----------

    # Rule 7: an owner only sees and changes the dishes of THEIR OWN restaurant
    #         (the same check as Rule 4: missing -> 404, someone else's -> 403).
    #         The owner sees every status except removed, so they can see what is still pending.
    def my_dishes(self, owner_id: int, restaurant_id: int):
        self._own(owner_id, restaurant_id)
        return self.restaurant_repo.list_owner_dishes(restaurant_id)

    # Rule 8: a NEW dish always starts as "pending" (customers can't see it or order it yet).
    #         Dishes can be added while the restaurant itself is still pending, so the admin
    #         can check the restaurant together with its menu.
    def add_dish(self, owner_id: int, restaurant_id: int, data: DishIn) -> MenuItem:
        self._own(owner_id, restaurant_id)
        dish = MenuItem(restaurant_id=restaurant_id, status=PENDING)   # never live without an admin
        self._fill(dish, data)
        return self.restaurant_repo.add_dish(dish)

    # Copies what the owner sent onto the dish (used by add and edit)
    def _fill(self, dish: MenuItem, data: DishIn):
        dish.name = data.name.strip()
        dish.description = data.description
        dish.section = data.section
        dish.price = data.price
        dish.diet_type = data.diet_type
        dish.halal_status = data.halal_status
        dish.prep_minutes = data.prep_minutes
        dish.is_available = data.is_available
        dish.emoji = data.emoji          # NEW (#46): None = the page guesses one from the name
        # the ticked names -> Allergen rows; SQLAlchemy then fills the menu_item_allergens link table
        dish.allergens = list(self.restaurant_repo.get_allergens(data.allergens))

    # Rule 9: the dish must exist, belong to THIS restaurant and not be removed (else 404),
    #         and the restaurant must be the owner's (Rule 7)
    def _own_dish(self, owner_id: int, restaurant_id: int, dish_id: int) -> MenuItem:
        self._own(owner_id, restaurant_id)
        dish = next((d for d in self.restaurant_repo.list_owner_dishes(restaurant_id) if d.id == dish_id), None)
        if dish is None:
            raise DishNotFoundError("Dish not found")
        return dish

    # Rule 10: ANY change (name, price, allergens...) sends the dish back to "pending",
    #          so a wrong price or a missing allergen can't go live without the admin checking.
    #          The old rejection reason is cleared. Sizes (if the dish has any) are not touched.
    def edit_dish(self, owner_id: int, restaurant_id: int, dish_id: int, data: DishIn) -> MenuItem:
        dish = self._own_dish(owner_id, restaurant_id, dish_id)
        self._fill(dish, data)
        dish.status = PENDING
        dish.rejection_reason = None
        return self.restaurant_repo.update_dish(dish)

    # Rule 11: "Sold out" / "back in stock" does NOT need the admin (status stays the same),
    #          because the kitchen must be able to switch it straight away.
    def set_availability(self, owner_id: int, restaurant_id: int, dish_id: int, is_available: bool) -> MenuItem:
        dish = self._own_dish(owner_id, restaurant_id, dish_id)
        dish.is_available = is_available
        return self.restaurant_repo.update_dish(dish)

    # Rule 12: "remove" = status "removed", NOT a real DELETE: old orders still point to the dish.
    def remove_dish(self, owner_id: int, restaurant_id: int, dish_id: int):
        dish = self._own_dish(owner_id, restaurant_id, dish_id)
        dish.status = REMOVED
        self.restaurant_repo.update_dish(dish)

    # ---------- NEW (#46): the restaurant photo ----------

    def _storage(self):
        if self.photo_storage is None:
            raise PhotosOffError("Photo uploads are not set up yet")
        return self.photo_storage

    # Rule 13: only the owner (Rule 4) gets an upload link for THEIR restaurant: a pre-signed S3
    #          POST that works for 5 minutes, for ONE new key, JPG or PNG, 5 MB at most.
    #          S3 itself checks the type and size, so the browser can't get round it.
    def photo_upload(self, owner_id: int, restaurant_id: int, content_type: str) -> dict:
        self._own(owner_id, restaurant_id)
        storage = self._storage()
        key = storage.new_key(restaurant_id, content_type)
        form = storage.upload_form(key, content_type)          # PhotoStorageError -> 503
        return {"url": form["url"], "fields": form["fields"], "key": key}

    # Rule 14: after the upload, the owner sends the key back. It must be one of THIS restaurant's
    #          keys and really be in S3. A new photo sends the restaurant back to "pending",
    #          so the admin sees it before customers do (Rule 5 again).
    def save_photo(self, owner_id: int, restaurant_id: int, key: str) -> Restaurant:
        restaurant = self._own(owner_id, restaurant_id)
        storage = self._storage()
        if not key.startswith(f"restaurants/{restaurant_id}/"):
            raise BadPhotoError("That photo is not for this restaurant")
        if not storage.exists(key):                             # PhotoStorageError -> 503
            raise BadPhotoError("The photo didn't finish uploading. Please try again.")
        restaurant.photo_key = key
        restaurant.status = PENDING
        restaurant.rejection_reason = None
        return self.restaurant_repo.update(restaurant)

    # Rule 15: an owner only sees the orders of THEIR OWN restaurants. With restaurant_id,
    #          only that restaurant (missing -> 404, someone else's -> 403, as Rule 4).
    # Rule 16: only PAID orders (an unpaid order never reaches the kitchen), from today
    #          (since midnight UK time), newest first. Cancelled ones stay in the list,
    #          so the kitchen can see an order was called off.
    # Rule 17: no customer name, address or phone: the kitchen only sees the dishes,
    #          the times and the postcode area (e.g. "IG1").
    def my_orders(self, owner_id: int, restaurant_id: int | None = None) -> OwnerOrdersOut:
        if restaurant_id is not None:
            restaurant_ids = [self._own(owner_id, restaurant_id).id]          # Rule 15
        else:
            restaurant_ids = [r.id for r in self.my_restaurants(owner_id)]   # Rule 15
        midnight_uk = uk_now().replace(hour=0, minute=0, second=0, microsecond=0)
        orders = self.order_repo.list_for_restaurants(restaurant_ids, since=midnight_uk)  # Rule 16
        return OwnerOrdersOut(
            server_time=datetime.now(timezone.utc),
            orders=[OwnerOrderOut(
                id=order.id,
                order_number=order_number(order.id),
                restaurant_id=order.restaurant_id,
                restaurant_name=order.restaurant.name,
                status=order.status,
                paid_at=order.paid_at,
                ready_at=order.ready_at,
                pickup_at=order.pickup_at,
                cancelled_at=order.cancelled_at,
                items_subtotal=order.items_subtotal,
                delivery_area=order.delivery_postcode.split(" ")[0],          # Rule 17
                items=[OwnerOrderItemOut.model_validate(item) for item in order.items],
            ) for order in orders])
