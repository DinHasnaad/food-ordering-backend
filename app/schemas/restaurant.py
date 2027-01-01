# restaurant.py (schemas)
# The SHAPE of the data the menu endpoint sends back to the browser.
# Pydantic checks each field and turns the database rows into JSON.

from pydantic import BaseModel, ConfigDict


# NEW (#53): one size of a dish, e.g. Large for £5.49 (from menu_item_sizes)
class SizeOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int                    # the cart will send this size_id later (#15)
    name: str
    price: float


# NEW (#55): one allergen of a dish, e.g. {"name": "milk"}
class AllergenOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    name: str


# One dish on the menu
class MenuItemOut(BaseModel):
    # from_attributes=True lets Pydantic read a SQLAlchemy row (item.name)
    # instead of needing a dictionary (item["name"])
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    description: str | None
    section: str               # Starters, Mains, Desserts or Drinks
    price: float               # Numeric in the database, sent as a normal number e.g. 4.99
    photo_url: str | None
    diet_type: str             # vegetarian, vegan or non_veg
    halal_status: str          # halal, non_halal or not_applicable
    prep_minutes: int          # how long the kitchen needs (feeds the countdown later)
    is_available: bool         # False = shown greyed out, cannot be added to the cart
    emoji: str | None = None   # NEW (#46): the owner's chosen emoji; None = the page guesses one
    sizes: list[SizeOut] = []           # NEW (#53): [] = one size only, use "price"
    allergens: list[AllergenOut] = []   # NEW (#55): [] = no allergens


# One heading on the menu page, e.g. "Mains" and the dishes under it
class MenuSection(BaseModel):
    section: str
    items: list[MenuItemOut]


# NEW (menu header): the newest written review, shown on the right of the menu header
# e.g. {"stars": 5, "comment": "Hot, fast and well wrapped."}
class LatestReview(BaseModel):
    stars: int
    comment: str


# The whole reply: the restaurant's details plus its menu split into sections
class RestaurantMenu(BaseModel):
    id: int
    name: str
    cuisine: str
    address_line: str          # NEW: shown at the top of the menu page (frontend #3)
    postcode: str              # NEW
    opening_hours: dict        # the JSONB column, e.g. {"mon": ["08:00", "22:00"], ...}
    delivery_fee: float
    is_open: bool              # worked out from opening_hours and UK time (#28)
    open_label: str            # e.g. "Open until 23:00" or "Closed, opens at 11:00"
    sections: list[MenuSection]
    # NEW (#38): average stars (e.g. 4.3) and how many ratings; None + 0 = "New"
    rating_average: float | None = None
    rating_count: int = 0
    # NEW (menu header, screenshot 02): the short line under the name ("Wraps, sides, cold
    # drinks"), the photo (None = emoji), miles away (None = location not known) and
    # the newest written review (None = no written reviews yet)
    description: str | None = None
    photo_url: str | None = None
    distance_miles: float | None = None
    latest_review: LatestReview | None = None


# One restaurant card on the Home page (GET /api/restaurants)
class RestaurantCard(BaseModel):
    id: int
    name: str
    cuisine: str
    description: str | None
    photo_url: str | None
    delivery_fee: float
    is_open: bool
    open_label: str
    # NEW (#17): miles from the customer, e.g. 0.4. None when we don't know where they are.
    distance_miles: float | None = None
    # NEW (#72): about how many minutes from ordering to the door, and whether that is
    # within SnackTrack's 20-minute promise. None when we don't know where they are.
    estimated_minutes: int | None = None
    is_quick: bool | None = None
    # NEW (#38): average stars (e.g. 4.3) and how many ratings; None + 0 = "New"
    rating_average: float | None = None
    rating_count: int = 0
    # NEW (tile labels): the icons on the tile, in a fixed order, e.g. ["halal", "veg", "fish"].
    # Possible values: halal, non_halal, veg, vegan, fish. Empty = no food dishes yet.
    labels: list[str] = []


# NEW (#36): one search result = the normal restaurant card + the dishes that matched,
# e.g. searching "wrap" at Wrap Rapid -> ["Chicken Shawarma Wrap", "Falafel & Hummus Wrap"].
# Empty list = the restaurant itself matched (its name, cuisine or description).
class SearchResult(RestaurantCard):
    matching_dishes: list[str] = []


# NEW (#42): one dish in the Home page "Ready fast near you" row
# (GET /api/restaurants/ready-fast), e.g. Sea Salt Crisps, 0 min, at Crunch Corner
class ReadyFastDish(BaseModel):
    id: int
    name: str
    section: str               # Starters, Mains, Desserts or Drinks (picks the placeholder emoji)
    price: float               # the normal price (the first size's price for sized dishes)
    prep_minutes: int          # 0 = ready now (crisps, cans)
    diet_type: str
    halal_status: str
    restaurant_id: int         # the tile links to this restaurant's menu
    restaurant_name: str
    emoji: str | None = None   # NEW (#46): the owner's chosen emoji; None = the page guesses one
