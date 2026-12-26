# admin/service.py (#47)
# The RULES for the admin checking new and changed restaurants and dishes.
# It is GIVEN the restaurant repository (a fake one in the tests).
# NEW (#48): and the platform_settings repository, for the fee settings (Rules 5-6).

from app.admin.schemas import PendingDishOut, PendingOut, PendingRestaurantOut, ReviewOut
from app.admin.schemas import SettingsIn, SettingsOut   # NEW (#48)
from app.models.restaurant import APPROVED, PENDING, REJECTED, REMOVED
from app.restaurant.schemas import OwnerDishOut


class ReviewNotFoundError(Exception):        # no such restaurant / dish (or removed) -> 404
    pass


class NotPendingError(Exception):            # already approved or rejected -> 409
    pass


class AdminService:
    # CHANGED (#48): + settings_repo (None in the tests that only check approve / reject)
    def __init__(self, restaurant_repo, settings_repo=None):
        self.restaurant_repo = restaurant_repo
        self.settings_repo = settings_repo

    # Rule 1: the admin sees EVERYTHING that is pending (restaurants and dishes), oldest first
    def pending(self) -> PendingOut:
        # CHANGED (#46): .of() adds a fresh photo link, so the admin sees the photo before approving
        restaurants = [PendingRestaurantOut.of(r)
                       for r in self.restaurant_repo.list_pending_restaurants()]
        # each row is (dish, restaurant name): the owner's view of the dish + the name = one PendingDishOut
        dishes = [PendingDishOut(**OwnerDishOut.model_validate(dish).model_dump(), restaurant_name=name)
                  for dish, name in self.restaurant_repo.list_pending_dishes()]
        return PendingOut(restaurants=restaurants, dishes=dishes)

    # Rule 2: only something that is PENDING can be approved or rejected
    #         (missing or removed -> 404, already approved/rejected -> 409).
    #         An owner's edit puts it back to pending, so it comes back to the admin anyway.
    def _check_pending(self, thing, what: str):
        if thing is None or thing.status == REMOVED:
            raise ReviewNotFoundError(f"{what} not found")
        if thing.status != PENDING:
            raise NotPendingError(f"This {what.lower()} is already {thing.status}")

    # Rule 3: approve = "approved": customers can see it now, and any old reason is cleared.
    #         (A dish shows on the menu only when its restaurant is approved too.)
    def _approve(self, thing) -> ReviewOut:
        thing.status = APPROVED
        thing.rejection_reason = None
        return ReviewOut(id=thing.id, status=thing.status, rejection_reason=None)

    # Rule 4: reject = "rejected" WITH a reason the owner can see and act on
    #         (the reason is checked in RejectIn: at least 3 letters)
    def _reject(self, thing, reason: str) -> ReviewOut:
        thing.status = REJECTED
        thing.rejection_reason = reason
        return ReviewOut(id=thing.id, status=thing.status, rejection_reason=reason)

    def approve_restaurant(self, restaurant_id: int) -> ReviewOut:
        restaurant = self.restaurant_repo.get_by_id(restaurant_id)
        self._check_pending(restaurant, "Restaurant")
        answer = self._approve(restaurant)
        self.restaurant_repo.update(restaurant)
        return answer

    def reject_restaurant(self, restaurant_id: int, reason: str) -> ReviewOut:
        restaurant = self.restaurant_repo.get_by_id(restaurant_id)
        self._check_pending(restaurant, "Restaurant")
        answer = self._reject(restaurant, reason)
        self.restaurant_repo.update(restaurant)
        return answer

    def approve_dish(self, dish_id: int) -> ReviewOut:
        dish = self.restaurant_repo.get_dish(dish_id)
        self._check_pending(dish, "Dish")
        answer = self._approve(dish)
        self.restaurant_repo.update_dish(dish)
        return answer

    def reject_dish(self, dish_id: int, reason: str) -> ReviewOut:
        dish = self.restaurant_repo.get_dish(dish_id)
        self._check_pending(dish, "Dish")
        answer = self._reject(dish, reason)
        self.restaurant_repo.update_dish(dish)
        return answer

    # ---------- NEW (#48): platform fees ----------

    # Rule 5: the admin sees the fee settings exactly as they are saved now
    def get_settings(self) -> SettingsOut:
        return SettingsOut.model_validate(self.settings_repo.get())

    # Rule 6: the admin changes them. The limits (markup 0-50%, no negative fees) are checked
    #         by SettingsIn before this runs. From now on every checkout uses the new values;
    #         orders already placed keep the amounts they were charged (they saved them).
    def update_settings(self, data: SettingsIn) -> SettingsOut:
        settings = self.settings_repo.get()
        settings.service_fee_percent = data.service_fee_percent
        settings.delivery_fee = data.delivery_fee
        settings.surcharge_on = data.surcharge_on
        settings.surcharge_amount = data.surcharge_amount
        settings.surcharge_label = data.surcharge_label
        return SettingsOut.model_validate(self.settings_repo.update(settings))
