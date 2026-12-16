# restaurant_repository.py
# The ONLY place that reads or writes the "restaurants" and "menu_items" tables.
# It follows the BaseRepository contract (the 5 methods) and adds get_menu_items.

from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload   # NEW (#53, #55): selectinload

from app.models.menu_item import MenuItem
from app.models.restaurant import Restaurant
from app.repositories.base import BaseRepository


class RestaurantRepository(BaseRepository):
    # We are GIVEN a database session (same idea as UserRepository)
    def __init__(self, db: Session):
        self.db = db

    # SELECT * FROM restaurants WHERE id = ?   (None if not found)
    def get_by_id(self, item_id: int):
        return self.db.get(Restaurant, item_id)

    # SELECT * FROM restaurants
    def list(self):
        return self.db.scalars(select(Restaurant)).all()

    # EXTRA (#72): the longest prep time of each restaurant's AVAILABLE dishes, in ONE query:
    # SELECT restaurant_id, MAX(prep_minutes) FROM menu_items
    # WHERE is_available GROUP BY restaurant_id
    # Returns a dict, e.g. {1: 8, 2: 1, 4: 6}
    def longest_prep_by_restaurant(self) -> dict[int, int]:
        query = (select(MenuItem.restaurant_id, func.max(MenuItem.prep_minutes))
                 .where(MenuItem.is_available)
                 .group_by(MenuItem.restaurant_id))
        return {restaurant_id: longest for restaurant_id, longest in self.db.execute(query).all()}

    # INSERT a new restaurant (used later by the owner story #44)
    def add(self, restaurant: Restaurant):
        self.db.add(restaurant)
        self.db.commit()
        self.db.refresh(restaurant)
        return restaurant

    # Save changes to a restaurant that already exists
    def update(self, restaurant: Restaurant):
        self.db.commit()
        self.db.refresh(restaurant)
        return restaurant

    # DELETE FROM restaurants WHERE id = ?
    def delete(self, restaurant: Restaurant):
        self.db.delete(restaurant)
        self.db.commit()

    # EXTRA method for restaurants only:
    # SELECT * FROM menu_items WHERE restaurant_id = ? ORDER BY id
    # Returns every dish of one restaurant, including unavailable ones.
    # NEW (#53, #55): selectinload loads ALL the dishes' sizes in ONE extra query
    # and ALL their allergens in ONE more, instead of one query per dish
    # (that slow "one query per row" problem is called N+1).
    def get_menu_items(self, restaurant_id: int):
        query = (
            select(MenuItem)
            .where(MenuItem.restaurant_id == restaurant_id)
            .options(selectinload(MenuItem.sizes), selectinload(MenuItem.allergens))
            .order_by(MenuItem.id)
        )
        return self.db.scalars(query).all()

    # NEW (#15): ONE dish with its sizes, for the cart. None if not found.
    def get_menu_item(self, menu_item_id: int):
        query = (
            select(MenuItem)
            .where(MenuItem.id == menu_item_id)
            .options(selectinload(MenuItem.sizes))
        )
        return self.db.scalars(query).first()
