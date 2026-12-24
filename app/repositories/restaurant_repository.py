# restaurant_repository.py
# The ONLY place that reads or writes the "restaurants" and "menu_items" tables.
# It follows the BaseRepository contract (the 5 methods) and adds get_menu_items,
# and (#36) search for the search box.

from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload   # NEW (#53, #55): selectinload

from app.models.menu_item import MenuItem
from app.models.restaurant import APPROVED, REMOVED, Restaurant
from app.repositories.base import BaseRepository


class RestaurantRepository(BaseRepository):
    # We are GIVEN a database session (same idea as UserRepository)
    def __init__(self, db: Session):
        self.db = db

    # SELECT * FROM restaurants WHERE id = ?   (None if not found)
    def get_by_id(self, item_id: int):
        return self.db.get(Restaurant, item_id)

    # SELECT * FROM restaurants WHERE status = 'approved'
    # CHANGED (#44): only LIVE restaurants. This list feeds everything customers see
    # (Home page, search, "Ready fast", the assistant), so pending ones never show up.
    def list(self):
        return self.db.scalars(select(Restaurant).where(Restaurant.status == APPROVED)).all()

    # NEW (#44): one owner's restaurants (any status except removed), newest first
    # SELECT * FROM restaurants WHERE owner_id = ? AND status <> 'removed' ORDER BY id DESC
    def list_by_owner(self, owner_id: int):
        return self.db.scalars(select(Restaurant)
                               .where(Restaurant.owner_id == owner_id, Restaurant.status != REMOVED)
                               .order_by(Restaurant.id.desc())).all()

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

    # EXTRA (#42): the available dishes of the given restaurants, quickest first, in ONE query:
    # SELECT * FROM menu_items WHERE restaurant_id IN (...) AND is_available
    # ORDER BY prep_minutes, price, id
    # (no ": list[int]" type hint here: inside this class "list" means the list() method above)
    def quickest_dishes(self, restaurant_ids):
        if not restaurant_ids:
            return []          # "IN ()" with nothing in it: no need to ask the database
        query = (select(MenuItem)
                 .where(MenuItem.restaurant_id.in_(restaurant_ids), MenuItem.is_available)
                 .order_by(MenuItem.prep_minutes, MenuItem.price, MenuItem.id))
        return self.db.scalars(query).all()

    # EXTRA (#36): full-text search. Returns {restaurant id: [names of matching dishes]}.
    # websearch_to_tsquery('english', 'pizzas') turns the typed words into stems ('pizza'),
    # the same way the search_vector columns were made, so "pizzas" finds "Pizza".
    # "@@" = PostgreSQL's "does this tsvector match this tsquery?"
    # Both WHERE clauses can use the GIN indexes. Two small queries:
    #   1. SELECT id FROM restaurants WHERE search_vector @@ query
    #   2. SELECT restaurant_id, name FROM menu_items
    #      WHERE is_available AND search_vector @@ query
    def search(self, words: str) -> dict:
        query = func.websearch_to_tsquery("english", words)
        matches = {}       # e.g. {1: ["Chicken Shawarma Wrap"], 4: []}
        # 1. restaurants whose name, cuisine or description match
        for restaurant_id in self.db.scalars(
                select(Restaurant.id).where(Restaurant.search_vector.op("@@")(query))):
            matches.setdefault(restaurant_id, [])
        # 2. dishes whose name or description match (available ones only)
        dish_query = (select(MenuItem.restaurant_id, MenuItem.name)
                      .where(MenuItem.is_available, MenuItem.search_vector.op("@@")(query))
                      .order_by(MenuItem.name))
        for restaurant_id, dish_name in self.db.execute(dish_query).all():
            matches.setdefault(restaurant_id, []).append(dish_name)
        return matches
