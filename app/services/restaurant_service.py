# restaurant_service.py
# The RULES for browsing restaurants. It never touches the database directly;
# it asks the repository, then shapes the answer.

from app.models.menu_item import SECTIONS     # ("Starters", "Mains", "Desserts", "Drinks")
from app.models.menu_item import DIET_TYPES, HALAL_STATUSES   # NEW (#37): the allowed filter values
from app.models.allergen import UK_ALLERGENS  # NEW (#55): the 14 allowed allergen names
from datetime import datetime

from app.distance import miles_between      # NEW (#17)
from app.models.restaurant import is_live      # NEW (#44)
from app.delivery_time import QUICK_MINUTES, delivery_minutes   # NEW (#72)
from app.opening_hours import open_status, uk_now
from app.schemas.restaurant import MenuItemOut, MenuSection, RestaurantCard, RestaurantMenu
from app.schemas.restaurant import SearchResult   # NEW (#36)
from app.schemas.restaurant import ReadyFastDish  # NEW (#42)
from app.schemas.restaurant import LatestReview   # NEW (menu header)
from app.photo_storage import restaurant_photo_url   # NEW (#46): owner's photo from S3 (or None)

MIN_SEARCH_LENGTH = 2    # NEW (#36): shorter words are ignored ("a" would match nothing useful)
READY_FAST_COUNT = 5     # NEW (#42): how many dishes the "Ready fast near you" row shows

# NEW (home diet filters): the Home page buttons and the dish labels each one means.
# "veg" = vegetarian OR vegan dishes (a vegan dish is vegetarian too).
DIET_BUTTONS = {
    "veg": ["vegetarian", "vegan"],
    "non_veg": ["non_veg"],
}

# NEW (halal buttons): the Home page Halal / Non-halal buttons and the label each one means.
HALAL_BUTTONS = {
    "halal": ["halal"],
    "non_halal": ["non_halal"],
}

# NEW (home diet filters): search words that mean a dish LABEL, not a word in a name.
# Each one says which column to check and which values count. The typed words are
# tidied first (small letters, "-" and "_" become spaces), so "Non-Halal", "non halal"
# and "non_halal" all become "non halal".
LABEL_SEARCHES = {
    "non halal": ("halal", ["non_halal"]),
    "halal": ("halal", ["halal"]),
    "non veg": ("diet", ["non_veg"]),
    "nonveg": ("diet", ["non_veg"]),
    "veg": ("diet", ["vegetarian", "vegan"]),
    "veggie": ("diet", ["vegetarian", "vegan"]),
    "vegetarian": ("diet", ["vegetarian", "vegan"]),
    "vegan": ("diet", ["vegan"]),
}
# NEW (tile labels): the allergens that mean "fish or seafood" (names as in the allergens table)
SEAFOOD_ALLERGENS = ["fish", "crustaceans", "molluscs"]
# NEW (tile labels): the order the icons appear in on every tile
TILE_LABEL_ORDER = ["halal", "non_halal", "veg", "vegan", "fish"]
MAX_LABEL_DISHES = 3     # NEW: a label search lists at most 3 dish names per restaurant


# Raised when someone asks for a restaurant id that does not exist.
# The router turns it into a 404.
class RestaurantNotFoundError(Exception):
    pass


# NEW (#55): raised when free_from has a name that isn't one of the 14 UK allergens.
# The router turns it into a 400.
class UnknownAllergenError(Exception):
    pass


# NEW (#37): raised when diet or halal is not one of the allowed values.
# The router turns it into a 400.
class UnknownFilterError(Exception):
    pass


class RestaurantService:
    # The repository is passed in, so a test can pass a fake one instead
    # NEW (#38): rating_repo gives the average stars; None = no ratings known (most tests)
    # NEW (#48): settings_repo gives the admin's delivery fee; None = use each restaurant's own (tests)
    def __init__(self, restaurant_repo, rating_repo=None, settings_repo=None):
        self.restaurant_repo = restaurant_repo
        self.rating_repo = rating_repo
        self.settings_repo = settings_repo

    # NEW Rule 21 (#48): the delivery fee shown on tiles and menus = the admin's ONE fee for every
    # restaurant (the same number checkout charges). Without settings: the restaurant's own fee.
    def delivery_fee(self, restaurant) -> float:
        if self.settings_repo is not None:
            return float(self.settings_repo.get().delivery_fee)
        return float(restaurant.delivery_fee)

    # NEW Rule 13 (#38): every restaurant's (average, count) in one query, e.g. {1: (4.3, 27)}.
    # A restaurant missing from it has no ratings yet -> the page shows "New".
    def rating_summary(self) -> dict[int, tuple[float, int]]:
        if self.rating_repo is None:
            return {}
        return {rid: (round(avg, 1), count)
                for rid, (avg, count) in self.rating_repo.summary_by_restaurant().items()}

    # NEW Rule 27 (tile labels): each restaurant's tile icons come from its own food
    #          (drinks left out): "halal" / "non_halal" if it has such a dish, "veg" for a
    #          vegetarian dish, "vegan" for a vegan dish, "fish" for a dish with a seafood
    #          allergen. Nobody sets them by hand.
    # NEW Rule 28 (tile labels): the icons always come in the same order (TILE_LABEL_ORDER).
    # Returns e.g. {1: ["halal", "veg", "vegan"], 4: ["non_halal", "fish"]}
    def tile_labels(self) -> dict[int, list[str]]:
        found = {}   # restaurant id -> a set of labels (a set ignores duplicates)
        for restaurant_id, diet, halal, has_seafood in self.restaurant_repo.dish_label_rows(
                SEAFOOD_ALLERGENS):
            labels = found.setdefault(restaurant_id, set())
            if halal in ("halal", "non_halal"):      # "not_applicable" gives no icon
                labels.add(halal)
            if diet == "vegetarian":
                labels.add("veg")
            if diet == "vegan":
                labels.add("vegan")
            if has_seafood:
                labels.add("fish")
        # Rule 28: turn each set into a list in the fixed order
        return {restaurant_id: [label for label in TILE_LABEL_ORDER if label in labels]
                for restaurant_id, labels in found.items()}

    # Build the menu page data for one restaurant
    # "now" can be given by a test; normally it is None and we use the UK time right now
    # NEW (#55): free_from = allergens the customer can't eat, e.g. ["peanuts", "milk"]
    # NEW (#37): diet = "vegetarian", "vegan" or "non_veg"; halal = "halal" or "non_halal"
    # NEW (menu header): latitude/longitude = where the customer is, for "0.8 mi away"
    def get_menu(self, restaurant_id: int, now: datetime | None = None,
                 free_from: list[str] | None = None,
                 diet: str | None = None, halal: str | None = None,
                 latitude: float | None = None,
                 longitude: float | None = None) -> RestaurantMenu:
        # Rule 1: the restaurant must exist
        # CHANGED (#44): and be LIVE (approved). A pending, rejected or removed restaurant
        # gives the same 404 as one that doesn't exist, so customers can't find it by its id.
        restaurant = self.restaurant_repo.get_by_id(restaurant_id)
        if restaurant is None or not is_live(restaurant):
            raise RestaurantNotFoundError("Restaurant not found")

        # NEW Rule 6 (#55): every free_from name must be one of the 14 UK allergens
        free_from = free_from or []      # None -> empty list (no filter)
        for name in free_from:
            if name not in UK_ALLERGENS:
                raise UnknownAllergenError(f"Unknown allergen: {name}")

        # NEW Rule 8 (#37): diet must be one of the 3 diet types, halal must be "halal" or "non_halal"
        if diet is not None and diet not in DIET_TYPES:
            raise UnknownFilterError(f"Unknown diet: {diet}")
        if halal is not None and halal not in ("halal", "non_halal"):
            raise UnknownFilterError(f"Unknown halal filter: {halal}")

        # Get all its dishes (available and unavailable), with their sizes and allergens
        items = self.restaurant_repo.get_menu_items(restaurant_id)

        # NEW Rule 7 (#55): hide every dish that contains ANY of the free_from allergens.
        # any(...) is True if at least one of the dish's allergens is in the list.
        items = [item for item in items
                 if not any(allergen.name in free_from for allergen in item.allergens)]

        # NEW Rule 9 (#37): diet filter keeps only dishes of that diet type
        if diet is not None:
            items = [item for item in items if item.diet_type == diet]

        # NEW Rule 10 (#37): halal filter. "halal" keeps halal dishes AND meat-free ones
        # (not_applicable), because meat-free food is fine for someone who eats halal.
        # "non_halal" keeps only non-halal dishes.
        if halal == "halal":
            items = [item for item in items if item.halal_status in ("halal", "not_applicable")]
        elif halal == "non_halal":
            items = [item for item in items if item.halal_status == "non_halal"]

        # Rule 2: group dishes under their section, always in the order
        # Starters, Mains, Desserts, Drinks. Skip a section with no dishes.
        sections = []
        for section_name in SECTIONS:
            dishes = [item for item in items if item.section == section_name]
            if dishes:  # an empty list counts as False, so empty sections are skipped
                sections.append(
                    MenuSection(
                        section=section_name,
                        # model_validate turns each database row into a MenuItemOut
                        items=[MenuItemOut.model_validate(dish) for dish in dishes],
                    )
                )

        # Rule 3: unavailable dishes are KEPT (is_available=False) so the page
        # can show them greyed out as "Sold out" instead of hiding them.
        # Rule 4: is it open right now? (UK time, see app/opening_hours.py)
        is_open, open_label = open_status(restaurant.opening_hours, now or uk_now())
        # NEW Rule 13 (#38): average stars and count, (None, 0) = "New"
        average, count = self.rating_summary().get(restaurant.id, (None, 0))

        # NEW Rule 14 (menu header): miles away, only when the customer's location is known
        distance = None
        if latitude is not None and longitude is not None:
            distance = round(miles_between(latitude, longitude,
                                           restaurant.latitude, restaurant.longitude), 1)

        # NEW Rule 15 (menu header): the newest rating WITH a written comment
        # (star-only ratings are skipped); None = no written reviews yet
        latest = None
        if self.rating_repo is not None:
            review = self.rating_repo.latest_with_comment(restaurant.id)
            if review is not None:
                latest = LatestReview(stars=review.stars, comment=review.comment)

        return RestaurantMenu(
            id=restaurant.id,
            name=restaurant.name,
            cuisine=restaurant.cuisine,
            address_line=restaurant.address_line,   # NEW
            postcode=restaurant.postcode,           # NEW
            opening_hours=restaurant.opening_hours,
            delivery_fee=self.delivery_fee(restaurant),   # CHANGED (#48) Rule 21
            is_open=is_open,
            open_label=open_label,
            sections=sections,
            rating_average=average,     # NEW (#38)
            rating_count=count,         # NEW (#38)
            description=restaurant.description,     # NEW (menu header)
            photo_url=restaurant_photo_url(restaurant),   # CHANGED (#46): pre-signed S3 link
            distance_miles=distance,                # NEW Rule 14
            latest_review=latest,                   # NEW Rule 15
        )

    # All restaurants as Home page cards, each with its open/closed badge.
    # NEW (#17): if the customer's location is given, only restaurants that
    # deliver to them are kept, nearest first, with the distance in miles.
    # NEW Rule 22 (home diet filters): diet="veg" or "non_veg" keeps only restaurants that
    #          have at least one such dish (not counting drinks); any other value -> 400
    # NEW Rule 25 (halal buttons): halal="halal" or "non_halal" keeps only restaurants that
    #          have at least one such dish; any other value -> 400
    # NEW Rule 26 (halal buttons): a diet button AND a halal button together keep only
    #          restaurants that pass BOTH. Each is checked on its own (not on the same dish),
    #          because veggie dishes are labelled "not_applicable", so "Veg + Halal" on one
    #          dish would find nothing.
    def list_restaurants(self, now: datetime | None = None,
                         latitude: float | None = None,
                         longitude: float | None = None,
                         diet: str | None = None,
                         halal: str | None = None) -> list[RestaurantCard]:
        now = now or uk_now()   # "or": use the given time, otherwise UK time right now
        keep_ids = None         # None = keep every restaurant (no button pressed)
        if diet is not None:                                                  # Rule 22
            if diet not in DIET_BUTTONS:
                raise UnknownFilterError(f"Unknown diet: {diet}")
            keep_ids = set(self.restaurant_repo.dishes_with_labels(diet_types=DIET_BUTTONS[diet]))
        if halal is not None:                                                 # Rule 25
            if halal not in HALAL_BUTTONS:
                raise UnknownFilterError(f"Unknown halal filter: {halal}")
            halal_ids = set(self.restaurant_repo.dishes_with_labels(
                halal_statuses=HALAL_BUTTONS[halal]))
            # Rule 26: "&" = set intersection, the ids found in BOTH sets
            keep_ids = halal_ids if keep_ids is None else keep_ids & halal_ids
        # "is not None" (not just "if latitude"), because 0.0 is a real latitude
        know_location = latitude is not None and longitude is not None
        cards = []
        # NEW (#72): each restaurant's longest dish prep time, fetched ONCE for all of them
        longest_prep = self.restaurant_repo.longest_prep_by_restaurant() if know_location else {}
        ratings = self.rating_summary()     # NEW Rule 13 (#38): all averages in ONE query
        labels = self.tile_labels()         # NEW Rule 27 (tile labels): all labels in ONE query
        for restaurant in self.restaurant_repo.list():
            if keep_ids is not None and restaurant.id not in keep_ids:       # Rules 22, 25, 26
                continue
            distance = None
            minutes = None
            if know_location:
                distance = miles_between(latitude, longitude,
                                         restaurant.latitude, restaurant.longitude)
                # Rule 6: skip a restaurant whose delivery radius doesn't reach the customer
                if distance > restaurant.delivery_radius_miles:
                    continue   # "continue" = skip to the next restaurant in the loop
                # Rule 11 (#72): about how long to the door = longest prep + pickup + travel
                # (the same sum as the order countdown). A restaurant with no dishes counts as 0 prep.
                minutes = delivery_minutes([longest_prep.get(restaurant.id, 0)], distance)
            is_open, open_label = open_status(restaurant.opening_hours, now)
            average, count = ratings.get(restaurant.id, (None, 0))   # NEW (#38)
            cards.append(
                RestaurantCard(
                    id=restaurant.id,
                    name=restaurant.name,
                    cuisine=restaurant.cuisine,
                    description=restaurant.description,
                    photo_url=restaurant_photo_url(restaurant),   # CHANGED (#46): pre-signed S3 link
                    delivery_fee=self.delivery_fee(restaurant),   # CHANGED (#48) Rule 21
                    is_open=is_open,
                    open_label=open_label,
                    # round(..., 1) = one decimal place, e.g. 0.43 -> 0.4
                    distance_miles=round(distance, 1) if distance is not None else None,
                    estimated_minutes=minutes,
                    is_quick=(minutes <= QUICK_MINUTES) if minutes is not None else None,
                    rating_average=average,     # NEW (#38)
                    rating_count=count,         # NEW (#38)
                    labels=labels.get(restaurant.id, []),   # NEW Rule 27 (tile labels)
                )
            )
        # Rule 7: nearest first (only when we know the location)
        if know_location:
            cards = sorted(cards, key=lambda card: card.distance_miles)
            # Rule 12 (#72): quick ones (20 min or less) BEFORE slower ones.
            # sorted keeps the order inside each group, so each group stays nearest first.
            cards = sorted(cards, key=lambda card: not card.is_quick)
        # Rule 5: open restaurants first, then closed ones.
        # sorted keeps the order inside each group, so each group stays nearest first.
        return sorted(cards, key=lambda card: not card.is_open)

    # NEW (#36): GET /api/restaurants/search?q=pizza&lat=..&lng=..
    # Rule 14: fewer than 2 letters -> no results (and no database search at all)
    # Rule 15: PostgreSQL full-text search over restaurant name, cuisine and description,
    #          and dish name and description ("pizzas" also finds "Pizza")
    # Rule 16: results follow the SAME rules as the Home page list (only restaurants that
    #          deliver to me, quick and nearest first, open first), because we start from
    #          list_restaurants and only KEEP the ones that matched
    # Rule 17: each result says which dishes matched
    def search(self, words: str, now: datetime | None = None,
               latitude: float | None = None,
               longitude: float | None = None) -> list[SearchResult]:
        words = words.strip()
        if len(words) < MIN_SEARCH_LENGTH:                      # Rule 14
            return []
        label = self.label_search(words)                        # NEW Rule 23
        if label is not None:
            return label_results(label, self.list_restaurants(now, latitude, longitude))
        matches = self.restaurant_repo.search(words)            # Rule 15
        if not matches:
            return []
        cards = self.list_restaurants(now, latitude, longitude) # Rule 16
        return [SearchResult(**card.model_dump(), matching_dishes=matches[card.id])   # Rule 17
                for card in cards if card.id in matches]

    # NEW Rule 23 (home diet filters): a search for a dish LABEL ("non-halal", "Halal",
    #          "veg", "vegan", ...) finds restaurants with dishes that have that label.
    #          Full-text search can't do this: labels are not in the search words, and
    #          "-halal" would even mean "NOT halal" to websearch_to_tsquery.
    # Returns {restaurant id: [dish names]}, or None when the words are not a label.
    def label_search(self, words: str) -> dict | None:
        # tidy: small letters, "-" and "_" become spaces, extra spaces removed
        tidy = " ".join(words.lower().replace("-", " ").replace("_", " ").split())
        if tidy not in LABEL_SEARCHES:
            return None                  # not a label: use the normal full-text search
        column, values = LABEL_SEARCHES[tidy]
        if column == "halal":
            return self.restaurant_repo.dishes_with_labels(halal_statuses=values)
        return self.restaurant_repo.dishes_with_labels(diet_types=values)

    # NEW (#42): GET /api/restaurants/ready-fast?lat=..&lng=..
    # The Home page row "Ready fast near you": the dishes with the shortest prep time.
    # Rule 18: only dishes from restaurants that are OPEN now and (when the location is
    #          known) deliver to me, so we start from list_restaurants, like search does
    # Rule 19: shortest prep time first, then cheapest (the repository sorts them)
    # Rule 20: at most ONE dish per restaurant, so the row shows 5 different places
    #          instead of 5 kinds of crisps from the same shop
    def ready_fast(self, now: datetime | None = None,
                   latitude: float | None = None,
                   longitude: float | None = None,
                   count: int = READY_FAST_COUNT) -> list[ReadyFastDish]:
        cards = self.list_restaurants(now, latitude, longitude)
        names = {card.id: card.name for card in cards if card.is_open}      # Rule 18
        dishes = []
        used = set()        # restaurant ids that already have a dish in the row
        for dish in self.restaurant_repo.quickest_dishes(list(names)):      # Rule 19
            if dish.restaurant_id in used:                                   # Rule 20
                continue
            used.add(dish.restaurant_id)
            dishes.append(ReadyFastDish(
                id=dish.id, name=dish.name, section=dish.section, price=float(dish.price),
                prep_minutes=dish.prep_minutes, diet_type=dish.diet_type,
                halal_status=dish.halal_status, restaurant_id=dish.restaurant_id,
                restaurant_name=names[dish.restaurant_id],
                emoji=getattr(dish, "emoji", None)))   # NEW (#46); getattr: older test stand-ins
            if len(dishes) == count:
                break
        return dishes


# NEW Rule 24 (home diet filters): turn a label search into search results.
# Same order and delivery rules as the Home page (Rule 16), and each tile lists at most
# MAX_LABEL_DISHES dish names plus "+N more", because "veg" can match 10 dishes in one place.
def label_results(matches: dict, cards: list[RestaurantCard]) -> list[SearchResult]:
    results = []
    for card in cards:
        if card.id not in matches:
            continue
        names = matches[card.id]
        shown = names[:MAX_LABEL_DISHES]                     # the first 3 (A to Z)
        if len(names) > MAX_LABEL_DISHES:
            shown.append(f"+{len(names) - MAX_LABEL_DISHES} more")
        results.append(SearchResult(**card.model_dump(), matching_dishes=shown))
    return results
