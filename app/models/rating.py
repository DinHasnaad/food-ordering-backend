# rating.py (model) (#38)
# The ratings table: one row per rated order. A customer rates the RESTAURANT after
# their order is delivered, and the averages show on the Home tiles and the Menu page.

from sqlalchemy import (ARRAY, CheckConstraint, Column, DateTime, ForeignKey, Integer,
                        SmallInteger, String, func)

from app.database import Base

# The "What went well?" chips on the rating card (screenshot 08)
RATING_TAGS = ("fast", "hot_and_fresh", "well_packed", "order_correct", "good_value")


class Rating(Base):
    __tablename__ = "ratings"
    # CHECK in the database too, so even a bad INSERT outside the app can't save 0 or 6 stars
    __table_args__ = (CheckConstraint("stars BETWEEN 1 AND 5", name="ck_ratings_stars_1_to_5"),)

    id = Column(Integer, primary_key=True)
    # unique=True: ONE rating per order (a second one is refused by the database as well)
    order_id = Column(Integer, ForeignKey("orders.id", ondelete="CASCADE"),
                      nullable=False, unique=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    # index=True: the averages are worked out per restaurant, so look them up quickly
    restaurant_id = Column(Integer, ForeignKey("restaurants.id"), nullable=False, index=True)
    stars = Column(SmallInteger, nullable=False)                 # 1 to 5
    # The chips that were picked, e.g. ["fast", "hot_and_fresh"]; empty list if none
    tags = Column(ARRAY(String(30)), nullable=False, server_default="{}")
    comment = Column(String(500), nullable=True)                 # the optional short review
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
