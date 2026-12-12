# restaurant_service.py
# The RULES for browsing restaurants. It never touches the database directly;
# it asks the repository, then shapes the answer.

from app.models.menu_item import SECTIONS     # ("Starters", "Mains", "Desserts", "Drinks")
from datetime import datetime

from app.opening_hours import open_status, uk_now
from app.schemas.restaurant import MenuItemOut, MenuSection, RestaurantCard, RestaurantMenu


# Raised when someone asks for a restaurant id that does not exist.
# The router turns it into a 404.
class RestaurantNotFoundError(Exception):
    pass


class RestaurantService:
    # The repository is passed in, so a test can pass a fake one instead
    def __init__(self, restaurant_repo):
        self.restaurant_repo = restaurant_repo

    # Build the menu page data for one restaurant
    # "now" can be given by a test; normally it is None and we use the UK time right now
    def get_menu(self, restaurant_id: int, now: datetime | None = None) -> RestaurantMenu:
        # Rule 1: the restaurant must exist
        restaurant = self.restaurant_repo.get_by_id(restaurant_id)
        if restaurant is None:
            raise RestaurantNotFoundError("Restaurant not found")

        # Get all its dishes (available and unavailable)
        items = self.restaurant_repo.get_menu_items(restaurant_id)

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

        return RestaurantMenu(
            id=restaurant.id,
            name=restaurant.name,
            cuisine=restaurant.cuisine,
            opening_hours=restaurant.opening_hours,
            delivery_fee=float(restaurant.delivery_fee),
            is_open=is_open,
            open_label=open_label,
            sections=sections,
        )

    # All restaurants as Home page cards, each with its open/closed badge.
    # (Showing only restaurants that deliver to you, nearest first, comes with #17.)
    def list_restaurants(self, now: datetime | None = None) -> list[RestaurantCard]:
        now = now or uk_now()   # "or": use the given time, otherwise UK time right now
        cards = []
        for restaurant in self.restaurant_repo.list():
            is_open, open_label = open_status(restaurant.opening_hours, now)
            cards.append(
                RestaurantCard(
                    id=restaurant.id,
                    name=restaurant.name,
                    cuisine=restaurant.cuisine,
                    description=restaurant.description,
                    photo_url=restaurant.photo_url,
                    delivery_fee=float(restaurant.delivery_fee),
                    is_open=is_open,
                    open_label=open_label,
                )
            )
        # Rule 5: open restaurants first, then closed ones (sorted keeps the id order inside each group)
        return sorted(cards, key=lambda card: not card.is_open)
