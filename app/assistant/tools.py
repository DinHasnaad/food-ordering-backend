# tools.py (RAG step R1)
# FACTS the assistant can look up in the SnackTrack database. In step R3 the AI agent decides
# WHICH of these methods to call (they become its "tools"), but the answers always come from
# the database, never from the model's memory. That matters most for allergies.
#
# The methods reuse the existing services, so every rule the website follows (delivery area,
# open now, allergen and diet filters, "only MY orders") is followed here too.
#
# Rule 1: allergens must be real UK allergen names. Everyday words are turned into them
#         ("nuts" -> peanuts AND tree nuts, "dairy" -> milk). An unknown word is REFUSED
#         (UnknownAllergenError), so the assistant never silently ignores an allergy.
# Rule 2: find_dishes only shows restaurants that deliver to the customer's location
#         (when known) and are open now, quickest first (same as the Home page)
# Rule 3: find_dishes applies the SAME free-from, diet and halal filters as the menu page
#         (RestaurantService.get_menu), and leaves out sold-out dishes
# Rule 4: find_dishes with words keeps dishes whose name, description, section or the
#         restaurant's cuisine contains one of the words ("wrap" also finds "wraps")
# Rule 5: dish_facts gives the exact allergens, diet and halal label of dishes by name,
#         and says "no listed allergens" rather than an empty list
# Rule 6: my_order works only for the logged-in customer and only on THEIR orders
#         (it uses checkout_service, which already refuses other people's orders);
#         no order number = the newest order

import math
from datetime import datetime, timezone

from app.models.allergen import UK_ALLERGENS
from app.services.restaurant_service import UnknownAllergenError

MAX_DISHES = 8   # enough for the model to pick from, short enough to keep the prompt small

# Rule 1: everyday words -> the official UK allergen names used in the database
ALLERGEN_WORDS = {
    "nut": ["peanuts", "tree nuts"], "nuts": ["peanuts", "tree nuts"],
    "peanut": ["peanuts"], "tree nut": ["tree nuts"],
    "gluten": ["cereals containing gluten"], "wheat": ["cereals containing gluten"],
    "dairy": ["milk"], "lactose": ["milk"],
    "egg": ["eggs"],
    "shellfish": ["crustaceans", "molluscs"], "prawn": ["crustaceans"], "prawns": ["crustaceans"],
    "soy": ["soya"], "sesame seeds": ["sesame"],
}


# Rule 1: ["Nuts", "milk"] -> ["peanuts", "tree nuts", "milk"]; unknown word -> error
def to_uk_allergens(words: list[str] | None) -> list[str]:
    names = []
    for word in words or []:
        word = word.strip().lower()
        if word in UK_ALLERGENS:
            found = [word]
        elif word in ALLERGEN_WORDS:
            found = ALLERGEN_WORDS[word]
        else:
            raise UnknownAllergenError(f"Unknown allergen: {word}")
        names.extend(name for name in found if name not in names)   # no duplicates
    return names


# Rule 4: "Wraps" -> "wrap" so the plural still matches
def simple_word(word: str) -> str:
    word = word.strip().lower()
    return word[:-1] if len(word) > 3 and word.endswith("s") else word


# A dish as a small dictionary: the facts the model needs, nothing else
def dish_summary(dish, restaurant) -> dict:
    return {
        "dish": dish.name,
        "restaurant": restaurant.name,
        "restaurant_id": restaurant.id,
        "price": float(dish.price),
        "allergens": [a.name for a in dish.allergens] or "no listed allergens",   # Rule 5
        "diet": dish.diet_type,
        "halal": dish.halal_status,
        "prep_minutes": dish.prep_minutes,
        "available": dish.is_available,
    }


class AssistantTools:
    # checkout_service is only needed for my_order (it can be None in tests of the others)
    def __init__(self, restaurant_service, checkout_service=None):
        self.restaurant_service = restaurant_service
        self.checkout_service = checkout_service

    # Rules 1-4: dishes the customer can order now that fit their needs
    def find_dishes(self, words: str | None = None, free_from: list[str] | None = None,
                    diet: str | None = None, halal: str | None = None,
                    latitude: float | None = None, longitude: float | None = None,
                    now: datetime | None = None) -> list[dict]:
        allergens = to_uk_allergens(free_from)                                  # Rule 1
        wanted = [simple_word(w) for w in (words or "").split() if w.strip()]
        found = []
        cards = self.restaurant_service.list_restaurants(now, latitude, longitude)   # Rule 2
        for card in cards:
            if not card.is_open:                                                # Rule 2
                continue
            menu = self.restaurant_service.get_menu(card.id, now, free_from=allergens,
                                                    diet=diet, halal=halal)    # Rule 3
            for section in menu.sections:
                for dish in section.items:
                    if not dish.is_available:                                   # Rule 3
                        continue
                    searchable = " ".join([dish.name, dish.description or "",
                                           dish.section, card.cuisine]).lower()
                    if wanted and not any(word in searchable for word in wanted):   # Rule 4
                        continue
                    summary = dish_summary(dish, card)
                    summary["estimated_minutes"] = card.estimated_minutes   # None if no location
                    found.append(summary)
        return found[:MAX_DISHES]

    # Rule 5: exact facts for dishes whose name contains the given text, in every restaurant
    def dish_facts(self, dish_name: str) -> list[dict]:
        wanted = dish_name.strip().lower()
        facts = []
        for restaurant in self.restaurant_service.restaurant_repo.list():
            for dish in self.restaurant_service.restaurant_repo.get_menu_items(restaurant.id):
                if wanted and wanted in dish.name.lower():
                    facts.append(dish_summary(dish, restaurant))
        return facts[:MAX_DISHES]

    # Rule 6: the customer's order (newest, or the one with this number), as plain facts
    def my_order(self, user_id: int | None, order_number: str | None = None,
                 now: datetime | None = None) -> dict | None:
        if user_id is None or self.checkout_service is None:
            return None                              # not logged in -> nothing to show
        orders = self.checkout_service.list_orders(user_id)      # newest first, MY orders only
        if order_number:
            orders = [o for o in orders if o.order_number.upper() == order_number.strip().upper()]
        if not orders:
            return None
        order = self.checkout_service.get_order(user_id, orders[0].id)
        now = now or datetime.now(timezone.utc)
        minutes_left = None
        if order.promised_at and order.status in ("paid", "preparing", "out_for_delivery"):
            # math.ceil rounds UP to whole minutes (1.2 -> 2); never below 0 ("arriving now")
            seconds = (order.promised_at - now).total_seconds()
            minutes_left = max(0, math.ceil(seconds / 60))
        return {
            "order_number": order.order_number,
            "restaurant": order.restaurant_name,
            "status": order.status,
            "payment_status": order.payment_status,
            "promised_at": order.promised_at.isoformat() if order.promised_at else None,
            "minutes_left": minutes_left,
            "can_cancel": order.can_cancel,
            "items": [f"{item.quantity} x {item.name}" for item in order.items],
        }
