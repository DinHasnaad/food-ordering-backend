# rating_repository.py (#38)
# The ONLY place that reads or writes the "ratings" table.

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.rating import Rating


class RatingRepository:
    def __init__(self, db: Session):
        self.db = db

    # SELECT * FROM ratings WHERE order_id = ?   (None if the order isn't rated yet)
    def get_by_order(self, order_id: int) -> Rating | None:
        return self.db.scalars(select(Rating).where(Rating.order_id == order_id)).first()

    # INSERT INTO ratings ...
    def add(self, rating: Rating) -> Rating:
        self.db.add(rating)
        self.db.commit()
        self.db.refresh(rating)
        return rating

    # Every restaurant's average and count in ONE query:
    # SELECT restaurant_id, AVG(stars), COUNT(*) FROM ratings GROUP BY restaurant_id
    # -> {1: (4.3, 27), 2: (5.0, 1)}. Restaurants with no ratings are simply missing.
    def summary_by_restaurant(self) -> dict[int, tuple[float, int]]:
        query = (select(Rating.restaurant_id, func.avg(Rating.stars), func.count())
                 .group_by(Rating.restaurant_id))
        return {rid: (float(avg), count) for rid, avg, count in self.db.execute(query)}

    # How many 5-star, 4-star ... ratings one restaurant has (the bars on screenshot 08):
    # SELECT stars, COUNT(*) FROM ratings WHERE restaurant_id = ? GROUP BY stars
    # -> {5: 20, 4: 6, 1: 1}
    def count_by_stars(self, restaurant_id: int) -> dict[int, int]:
        query = (select(Rating.stars, func.count()).where(Rating.restaurant_id == restaurant_id)
                 .group_by(Rating.stars))
        return {stars: count for stars, count in self.db.execute(query)}


    # NEW (menu header): the newest rating of one restaurant that has a written comment
    # SELECT * FROM ratings WHERE restaurant_id = ? AND comment <> ''
    # ORDER BY created_at DESC, id DESC LIMIT 1        (None if nobody wrote a review yet)
    def latest_with_comment(self, restaurant_id: int) -> Rating | None:
        query = (select(Rating)
                 .where(Rating.restaurant_id == restaurant_id, Rating.comment.is_not(None),
                        Rating.comment != "")
                 .order_by(Rating.created_at.desc(), Rating.id.desc())
                 .limit(1))
        return self.db.scalars(query).first()
