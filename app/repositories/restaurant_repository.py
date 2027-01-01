# restaurant_repository.py
# The ONLY place that reads or writes the "restaurants" and "menu_items" tables.
# It follows the BaseRepository contract (the 5 methods) and adds get_menu_items,
# and (#36) search for the search box.

from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload   # NEW (#53, #55): selectinload

from app.models.allergen import Allergen          # NEW (#45): the owner ticks allergens by name
from app.models.allergen import menu_item_allergens   # NEW (tile labels): the dish-allergen link table
from app.models.menu_item import MenuItem
from app.models.restaurant import APPROVED, PENDING, REMOVED, Restaurant   # CHANGED (#47): + PENDING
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
    # WHERE is_available AND status = 'approved' GROUP BY restaurant_id
    # CHANGED (#45): approved dishes only (a pending dish isn't on the menu yet)
    # Returns a dict, e.g. {1: 8, 2: 1, 4: 6}
    def longest_prep_by_restaurant(self) -> dict[int, int]:
        query = (select(MenuItem.restaurant_id, func.max(MenuItem.prep_minutes))
                 .where(MenuItem.is_available, MenuItem.status == APPROVED)
                 .group_by(MenuItem.restaurant_id))
        return {restaurant_id: longest for restaurant_id, longest in self.db.execute(query).all()}

    # NEW (tile labels): the label mix of every restaurant's AVAILABLE, approved food, in ONE
    # query (drinks left out, the same as the Home page buttons). One row per DIFFERENT mix:
    #   (restaurant id, diet_type, halal_status, has_seafood)
    # e.g. (1, "non_veg", "halal", False), (1, "vegetarian", "not_applicable", False)
    # has_seafood = the dish lists fish, crustaceans or molluscs as an allergen.
    # SELECT DISTINCT restaurant_id, diet_type, halal_status,
    #        id IN (SELECT menu_item_id FROM menu_item_allergens JOIN allergens ...
    #               WHERE allergens.name IN ('fish', 'crustaceans', 'molluscs'))
    # FROM menu_items WHERE is_available AND status = 'approved' AND section <> 'Drinks'
    def dish_label_rows(self, seafood_allergens):
        # the ids of dishes with a seafood allergen (a "subquery": a SELECT inside a SELECT)
        seafood_dish_ids = (select(menu_item_allergens.c.menu_item_id)
                            .join(Allergen, Allergen.id == menu_item_allergens.c.allergen_id)
                            .where(Allergen.name.in_(seafood_allergens)))
        query = (select(MenuItem.restaurant_id, MenuItem.diet_type, MenuItem.halal_status,
                        MenuItem.id.in_(seafood_dish_ids))
                 .where(MenuItem.is_available, MenuItem.status == APPROVED,
                        MenuItem.section != "Drinks")
                 .distinct())   # DISTINCT = each mix once, not once per dish
        return [tuple(row) for row in self.db.execute(query).all()]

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
    # SELECT * FROM menu_items WHERE restaurant_id = ? AND status = 'approved' ORDER BY id
    # Returns every dish of one restaurant, including unavailable ones.
    # CHANGED (#45): approved dishes only. This feeds the customers' menu page and the
    # assistant, so a pending, rejected or removed dish never shows up there.
    # NEW (#53, #55): selectinload loads ALL the dishes' sizes in ONE extra query
    # and ALL their allergens in ONE more, instead of one query per dish
    # (that slow "one query per row" problem is called N+1).
    def get_menu_items(self, restaurant_id: int):
        query = (
            select(MenuItem)
            .where(MenuItem.restaurant_id == restaurant_id, MenuItem.status == APPROVED)
            .options(selectinload(MenuItem.sizes), selectinload(MenuItem.allergens))
            .order_by(MenuItem.id)
        )
        return self.db.scalars(query).all()

    # NEW (#45): the OWNER's view of one restaurant's dishes: every status except removed,
    # so the owner can see which ones are still pending or were rejected (and why).
    # SELECT * FROM menu_items WHERE restaurant_id = ? AND status <> 'removed' ORDER BY id
    def list_owner_dishes(self, restaurant_id: int):
        query = (
            select(MenuItem)
            .where(MenuItem.restaurant_id == restaurant_id, MenuItem.status != REMOVED)
            .options(selectinload(MenuItem.allergens))
            .order_by(MenuItem.id)
        )
        return self.db.scalars(query).all()

    # NEW (#45): the Allergen rows for the names the owner ticked, e.g. ["milk", "eggs"]
    # SELECT * FROM allergens WHERE name IN ('milk', 'eggs')
    def get_allergens(self, names):
        if not names:
            return []
        return self.db.scalars(select(Allergen).where(Allergen.name.in_(names))).all()

    # NEW (#45): INSERT a new dish
    def add_dish(self, dish: MenuItem):
        self.db.add(dish)
        self.db.commit()
        self.db.refresh(dish)
        return dish

    # NEW (#45): save changes to a dish that already exists
    def update_dish(self, dish: MenuItem):
        self.db.commit()
        self.db.refresh(dish)
        return dish

    # ---------- NEW (#47): for the admin ----------

    # Restaurants waiting for the admin, oldest first (the first one in is checked first)
    # SELECT * FROM restaurants WHERE status = 'pending' ORDER BY id
    def list_pending_restaurants(self):
        return self.db.scalars(select(Restaurant).where(Restaurant.status == PENDING)
                               .order_by(Restaurant.id)).all()

    # Dishes waiting for the admin, oldest first, each with its restaurant's name, in ONE query:
    # SELECT menu_items.*, restaurants.name FROM menu_items
    # JOIN restaurants ON restaurants.id = menu_items.restaurant_id
    # WHERE menu_items.status = 'pending' AND restaurants.status <> 'removed' ORDER BY menu_items.id
    # Returns a list of (dish, restaurant name) pairs.
    def list_pending_dishes(self):
        query = (select(MenuItem, Restaurant.name)
                 .join(Restaurant, Restaurant.id == MenuItem.restaurant_id)
                 .where(MenuItem.status == PENDING, Restaurant.status != REMOVED)
                 .options(selectinload(MenuItem.allergens))
                 .order_by(MenuItem.id))
        return self.db.execute(query).all()

    # ONE dish by its id, any status (None if not found)
    def get_dish(self, dish_id: int):
        return self.db.get(MenuItem, dish_id)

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
    # AND status = 'approved' ORDER BY prep_minutes, price, id   (CHANGED #45: approved only)
    # (no ": list[int]" type hint here: inside this class "list" means the list() method above)
    def quickest_dishes(self, restaurant_ids):
        if not restaurant_ids:
            return []          # "IN ()" with nothing in it: no need to ask the database
        query = (select(MenuItem)
                 .where(MenuItem.restaurant_id.in_(restaurant_ids), MenuItem.is_available,
                        MenuItem.status == APPROVED)
                 .order_by(MenuItem.prep_minutes, MenuItem.price, MenuItem.id))
        return self.db.scalars(query).all()

    # NEW (home diet filters): the AVAILABLE, approved dishes with certain labels, grouped by
    # restaurant. Used by the Home page Veg / Non-veg buttons and by searches such as
    # "non-halal" or "vegan". Returns {restaurant id: [dish names]}, e.g. {34: ["Bacon roll"]}.
    # SELECT restaurant_id, name FROM menu_items
    # WHERE is_available AND status = 'approved'
    #   AND diet_type IN (...)          -- only when diet_types is given
    #   AND halal_status IN (...)       -- only when halal_statuses is given
    #   AND section <> 'Drinks'         -- a can of cola is not why someone picks "Veg"
    # ORDER BY name
    def dishes_with_labels(self, diet_types=None, halal_statuses=None) -> dict:
        query = (select(MenuItem.restaurant_id, MenuItem.name)
                 .where(MenuItem.is_available, MenuItem.status == APPROVED,
                        MenuItem.section != "Drinks")
                 .order_by(MenuItem.name))
        if diet_types:
            query = query.where(MenuItem.diet_type.in_(diet_types))
        if halal_statuses:
            query = query.where(MenuItem.halal_status.in_(halal_statuses))
        matches = {}
        for restaurant_id, dish_name in self.db.execute(query).all():
            matches.setdefault(restaurant_id, []).append(dish_name)
        return matches

    # EXTRA (#36): full-text search. Returns {restaurant id: [names of matching dishes]}.
    # websearch_to_tsquery('english', 'pizzas') turns the typed words into stems ('pizza'),
    # the same way the search_vector columns were made, so "pizzas" finds "Pizza".
    # "@@" = PostgreSQL's "does this tsvector match this tsquery?"
    # Both WHERE clauses can use the GIN indexes. Two small queries:
    #   1. SELECT id FROM restaurants WHERE search_vector @@ query
    #   2. SELECT restaurant_id, name FROM menu_items
    #      WHERE is_available AND status = 'approved' AND search_vector @@ query   (CHANGED #45)
    def search(self, words: str) -> dict:
        query = func.websearch_to_tsquery("english", words)
        matches = {}       # e.g. {1: ["Chicken Shawarma Wrap"], 4: []}
        # 1. restaurants whose name, cuisine or description match
        for restaurant_id in self.db.scalars(
                select(Restaurant.id).where(Restaurant.search_vector.op("@@")(query))):
            matches.setdefault(restaurant_id, [])
        # 2. dishes whose name or description match (available ones only)
        dish_query = (select(MenuItem.restaurant_id, MenuItem.name)
                      .where(MenuItem.is_available, MenuItem.status == APPROVED,
                             MenuItem.search_vector.op("@@")(query))
                      .order_by(MenuItem.name))
        for restaurant_id, dish_name in self.db.execute(dish_query).all():
            matches.setdefault(restaurant_id, []).append(dish_name)
        return matches
