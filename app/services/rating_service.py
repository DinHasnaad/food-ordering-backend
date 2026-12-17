# rating_service.py (#38)
# The RULES for rating a restaurant after a delivered order.
#
# Rule 1: the order must exist and be MINE (someone else's order -> 404, we don't say which)
# Rule 2: only a DELIVERED order can be rated (400)
# Rule 3: one rating per order: a second one is refused (409)
# Rule 4: stars must be 1 to 5 and tags must be one of the 5 chips (checked by RatingIn -> 422)
# Rule 5: the rating counts for the order's RESTAURANT
# Rule 6: a restaurant's average = AVG(stars), rounded to 1 decimal; no ratings -> None ("New")

from sqlalchemy.exc import IntegrityError

from app.models.rating import Rating
from app.schemas.rating import RatingIn, RatingOut, RestaurantRatings


class OrderNotFoundError(Exception):       # 404
    pass


class NotDeliveredError(Exception):        # 400
    pass


class AlreadyRatedError(Exception):        # 409
    pass


# Rule 6: 4.3333 -> 4.3, and None stays None
def round_average(average: float | None) -> float | None:
    return round(average, 1) if average is not None else None


def to_rating_out(rating: Rating) -> RatingOut:
    return RatingOut(order_id=rating.order_id, stars=rating.stars, tags=list(rating.tags or []),
                     comment=rating.comment, created_at=rating.created_at)


class RatingService:
    # Both repositories are passed in, so a test can pass fakes instead
    def __init__(self, order_repo, rating_repo):
        self.order_repo = order_repo
        self.rating_repo = rating_repo

    # Rule 1: the order, only if it is mine
    def my_order(self, user_id: int, order_id: int):
        order = self.order_repo.get_by_id(order_id)
        if order is None or order.user_id != user_id:
            raise OrderNotFoundError("Order not found")
        return order

    # POST /api/orders/{id}/rating
    def rate_order(self, user_id: int, order_id: int, data: RatingIn) -> RatingOut:
        order = self.my_order(user_id, order_id)                      # Rule 1
        if order.status != "delivered":                               # Rule 2
            raise NotDeliveredError("You can rate an order once it has been delivered")
        if self.rating_repo.get_by_order(order_id) is not None:       # Rule 3
            raise AlreadyRatedError("You have already rated this order")
        rating = Rating(order_id=order.id, user_id=user_id,
                        restaurant_id=order.restaurant_id,             # Rule 5
                        stars=data.stars, tags=data.tags, comment=data.comment)
        try:
            return to_rating_out(self.rating_repo.add(rating))
        except IntegrityError:
            # Rule 3 again: two clicks at the same moment -> the UNIQUE order_id stops the 2nd
            raise AlreadyRatedError("You have already rated this order")

    # GET /api/orders/{id}/rating -> my rating, or None if not rated yet
    def my_rating(self, user_id: int, order_id: int) -> RatingOut | None:
        self.my_order(user_id, order_id)                              # Rule 1
        rating = self.rating_repo.get_by_order(order_id)
        return to_rating_out(rating) if rating is not None else None

    # GET /api/restaurants/{id}/ratings -> average, count and how many of each star
    def restaurant_ratings(self, restaurant_id: int) -> RestaurantRatings:
        by_stars = self.rating_repo.count_by_stars(restaurant_id)
        count = sum(by_stars.values())
        total_stars = sum(stars * n for stars, n in by_stars.items())
        return RestaurantRatings(
            restaurant_id=restaurant_id,
            average=round_average(total_stars / count if count else None),   # Rule 6
            count=count,
            by_stars={stars: by_stars.get(stars, 0) for stars in (5, 4, 3, 2, 1)},
        )
