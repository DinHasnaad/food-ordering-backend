# test_ratings.py (#38)
# Checks the rating rules (app/services/rating_service.py) and the averages on the
# restaurant tiles and menu, with fake repositories (no database needed).

from datetime import datetime, timezone
from types import SimpleNamespace

import pytest
from pydantic import ValidationError

from app.schemas.rating import RatingIn
from app.services.rating_service import (AlreadyRatedError, NotDeliveredError,
                                         OrderNotFoundError, RatingService)
from app.services.restaurant_service import RestaurantService
from tests.test_cart import MONDAY_NOON
from tests.test_menu import FakeRestaurantRepository


# Fake orders: order 1 delivered (customer 4, restaurant 1), order 2 still preparing,
# order 3 delivered but belongs to customer 9
class FakeOrderRepository:
    def __init__(self):
        self.orders = {
            1: SimpleNamespace(id=1, user_id=4, restaurant_id=1, status="delivered"),
            2: SimpleNamespace(id=2, user_id=4, restaurant_id=1, status="preparing"),
            3: SimpleNamespace(id=3, user_id=9, restaurant_id=1, status="delivered"),
        }

    def get_by_id(self, order_id):
        return self.orders.get(order_id)


# Fake ratings table: a list, with the same GROUP BY sums the real queries do
class FakeRatingRepository:
    def __init__(self):
        self.ratings = []

    def get_by_order(self, order_id):
        return next((r for r in self.ratings if r.order_id == order_id), None)

    def add(self, rating):
        rating.created_at = datetime(2026, 12, 17, 16, 0, tzinfo=timezone.utc)
        self.ratings.append(rating)
        return rating

    def summary_by_restaurant(self):
        summary = {}
        for r in self.ratings:
            total, count = summary.get(r.restaurant_id, (0, 0))
            summary[r.restaurant_id] = (total + r.stars, count + 1)
        return {rid: (total / count, count) for rid, (total, count) in summary.items()}

    # NEW (menu header): the newest rating with a comment (the last one added = the newest)
    def latest_with_comment(self, restaurant_id):
        written = [r for r in self.ratings
                   if r.restaurant_id == restaurant_id and getattr(r, "comment", None)]
        return written[-1] if written else None

    def count_by_stars(self, restaurant_id):
        counts = {}
        for r in self.ratings:
            if r.restaurant_id == restaurant_id:
                counts[r.stars] = counts.get(r.stars, 0) + 1
        return counts


def make_service():
    return RatingService(FakeOrderRepository(), FakeRatingRepository())


# Rules 1, 2, 5: my delivered order can be rated, and the rating goes to its restaurant
def test_rate_my_delivered_order():
    service = make_service()
    rating = service.rate_order(4, 1, RatingIn(stars=5, tags=["fast", "fast", "hot_and_fresh"],
                                               comment="  Still hot!  "))
    assert rating.stars == 5
    assert rating.tags == ["fast", "hot_and_fresh"]          # repeat dropped
    assert rating.comment == "Still hot!"                     # spaces trimmed
    assert service.rating_repo.ratings[0].restaurant_id == 1
    assert service.my_rating(4, 1).stars == 5


# Rule 2: an order that isn't delivered yet can't be rated
def test_rating_before_delivery_is_refused():
    with pytest.raises(NotDeliveredError):
        make_service().rate_order(4, 2, RatingIn(stars=4))


# Rule 3: a second rating for the same order is refused
def test_second_rating_is_refused():
    service = make_service()
    service.rate_order(4, 1, RatingIn(stars=4))
    with pytest.raises(AlreadyRatedError):
        service.rate_order(4, 1, RatingIn(stars=1))


# Rule 1: someone else's order (or one that doesn't exist) -> not found
def test_cannot_rate_someone_elses_order():
    service = make_service()
    with pytest.raises(OrderNotFoundError):
        service.rate_order(4, 3, RatingIn(stars=5))
    with pytest.raises(OrderNotFoundError):
        service.rate_order(4, 99, RatingIn(stars=5))


# Rule 4: 0 or 6 stars, or an unknown chip, never reach the service
@pytest.mark.parametrize("bad", [{"stars": 0}, {"stars": 6}, {"stars": 5, "tags": ["cheap"]}])
def test_bad_stars_or_tags_are_rejected(bad):
    with pytest.raises(ValidationError):
        RatingIn(**bad)


# Rule 6: average rounded to 1 decimal, plus how many of each star
def test_restaurant_average_and_bars():
    service = make_service()
    for order_id, stars in [(1, 5), (2, 4), (3, 4)]:
        service.rating_repo.add(SimpleNamespace(order_id=order_id, restaurant_id=1,
                                                stars=stars, tags=[], comment=None))
    summary = service.restaurant_ratings(1)
    assert summary.average == 4.3            # 13 / 3 = 4.333...
    assert summary.count == 3
    assert summary.by_stars == {5: 1, 4: 2, 3: 0, 2: 0, 1: 0}
    assert make_service().restaurant_ratings(1).average is None      # no ratings -> "New"


# Rule 13 (restaurant_service): the Home tiles and the menu show the average and count;
# a restaurant with no ratings shows None and 0 ("New")
def test_tiles_and_menu_show_average_stars():
    ratings = FakeRatingRepository()
    for order_id, stars in [(1, 5), (2, 4)]:
        ratings.add(SimpleNamespace(order_id=order_id, restaurant_id=1, stars=stars))
    service = RestaurantService(FakeRestaurantRepository(), ratings)
    cards = {card.id: card for card in service.list_restaurants(now=MONDAY_NOON)}
    assert (cards[1].rating_average, cards[1].rating_count) == (4.5, 2)    # Wrap Rapid
    assert (cards[2].rating_average, cards[2].rating_count) == (None, 0)   # Crunch Corner: "New"
    menu = service.get_menu(1, now=MONDAY_NOON)
    assert (menu.rating_average, menu.rating_count) == (4.5, 2)


# NEW Rule 15 (restaurant_service): the menu header shows the NEWEST written review;
# a star-only rating (no comment) is skipped, and no written reviews -> None
def test_menu_shows_latest_written_review():
    ratings = FakeRatingRepository()
    service = RestaurantService(FakeRestaurantRepository(), ratings)
    assert service.get_menu(1, now=MONDAY_NOON).latest_review is None    # nothing yet

    ratings.add(SimpleNamespace(order_id=1, restaurant_id=1, stars=4, comment="Good wraps"))
    ratings.add(SimpleNamespace(order_id=2, restaurant_id=1, stars=5,
                                comment="Hot, fast and well wrapped."))
    ratings.add(SimpleNamespace(order_id=3, restaurant_id=1, stars=3, comment=None))  # stars only
    review = service.get_menu(1, now=MONDAY_NOON).latest_review
    assert (review.stars, review.comment) == (5, "Hot, fast and well wrapped.")


# NEW Rule 14 (restaurant_service): miles away only when the customer's location is given
def test_menu_shows_distance_only_with_location():
    repo = FakeRestaurantRepository()
    wrap_rapid = repo.get_by_id(1)
    wrap_rapid.latitude, wrap_rapid.longitude = 51.5390, -0.1426     # Camden
    service = RestaurantService(repo)
    assert service.get_menu(1, now=MONDAY_NOON).distance_miles is None
    menu = service.get_menu(1, now=MONDAY_NOON, latitude=51.5450, longitude=-0.1426)
    assert menu.distance_miles == 0.4       # about 0.67 km north = 0.4 miles
