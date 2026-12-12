# restaurant_service.py
# The RULES for browsing restaurants. It never touches the database directly;
# it asks the repository, then shapes the answer.

from app.models.menu_item import SECTIONS     # ("Starters", "Mains", "Desserts", "Drinks")
from app.schemas.restaurant import MenuItemOut, MenuSection, RestaurantMenu


# Raised when someone asks for a restaurant id that does not exist.
# The router turns it into a 404.
class RestaurantNotFoundError(Exception):
    pass


class RestaurantService:
    # The repository is passed in, so a test can pass a fake one instead
    def __init__(self, restaurant_repo):
        self.restaurant_repo = restaurant_repo

    # Build the menu page data for one restaurant
    def get_menu(self, restaurant_id: int) -> RestaurantMenu:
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
        return RestaurantMenu(
            id=restaurant.id,
            name=restaurant.name,
            cuisine=restaurant.cuisine,
            opening_hours=restaurant.opening_hours,
            delivery_fee=float(restaurant.delivery_fee),
            sections=sections,
        )
