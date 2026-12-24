# cart_service.py
# The RULES for the cart (#15, #53). It never touches the database directly;
# it asks the repositories, then shapes the answer.

from datetime import datetime
from decimal import Decimal          # exact money maths (no 0.1 + 0.2 = 0.30000000000000004)

from app.models.cart_item import MAX_QUANTITY, CartItem
from app.models.restaurant import is_live      # NEW (#44)
from app.models.menu_item import is_live_dish  # NEW (#45)
from app.opening_hours import open_status, uk_now
from app.schemas.cart import CartAdd, CartLineOut, CartOut


# Each error below is turned into an HTTP status by the router.

# 404: the dish (or cart line) does not exist
class CartNotFoundError(Exception):
    pass


# 400: the dish can't be added (sold out, restaurant closed, wrong or missing size, too many)
class CannotAddError(Exception):
    pass


# 409: the cart already has food from ANOTHER restaurant
class OtherRestaurantError(Exception):
    pass


class CartService:
    # Both repositories are passed in, so a test can pass fakes instead.
    # "now" can be given by a test; normally None = UK time right now.
    def __init__(self, cart_repo, restaurant_repo, now: datetime | None = None):
        self.cart_repo = cart_repo
        self.restaurant_repo = restaurant_repo
        self.now = now

    # GET: build the cart page data for one customer
    def get_cart(self, user_id: int) -> CartOut:
        lines = self.cart_repo.get_lines(user_id)
        if not lines:   # empty list = empty cart
            return CartOut(restaurant_id=None, restaurant_name=None,
                           lines=[], item_count=0, total=0)

        # Rule 7: prices always come from the menu right now
        # (the size's price if a size was chosen, otherwise the dish price)
        line_outs = []
        total = Decimal("0")
        for line in lines:
            unit_price = line.size.price if line.size is not None else line.menu_item.price
            line_total = Decimal(str(unit_price)) * line.quantity
            total += line_total
            line_outs.append(CartLineOut(
                id=line.id,
                menu_item_id=line.menu_item_id,
                name=line.menu_item.name,
                size_id=line.size_id,
                size_name=line.size.name if line.size is not None else None,
                photo_url=line.menu_item.photo_url,
                unit_price=float(unit_price),
                quantity=line.quantity,
                line_total=float(line_total),
            ))

        # Every line is from the same restaurant (Rule 4), so the first one tells us which
        restaurant = self.restaurant_repo.get_by_id(lines[0].menu_item.restaurant_id)
        return CartOut(
            restaurant_id=restaurant.id,
            restaurant_name=restaurant.name,
            lines=line_outs,
            # sum(...) adds up the quantities, e.g. 2 wraps + 1 can = 3 items
            item_count=sum(line.quantity for line in lines),
            total=float(total),
        )

    # POST: add a dish (and size) to the customer's cart
    def add_item(self, user_id: int, data: CartAdd) -> CartOut:
        # Rule 1: the dish must exist
        dish = self.restaurant_repo.get_menu_item(data.menu_item_id)
        # CHANGED (#45): a dish that isn't approved (pending, rejected, removed) counts as "not found"
        if dish is None or not is_live_dish(dish):
            raise CartNotFoundError("Dish not found")

        # Rule 2: the dish must be available and its restaurant open right now
        if not dish.is_available:
            raise CannotAddError("Sorry, this dish is sold out")
        restaurant = self.restaurant_repo.get_by_id(dish.restaurant_id)
        # NEW (#44): a dish of a restaurant that isn't live counts as "not found"
        if not is_live(restaurant):
            raise CartNotFoundError("Dish not found")
        is_open, _ = open_status(restaurant.opening_hours, self.now or uk_now())
        if not is_open:
            raise CannotAddError(f"{restaurant.name} is closed right now")

        # Rule 3 (#53): a dish WITH sizes needs one of ITS sizes;
        # a dish WITHOUT sizes must not be given a size
        if dish.sizes:
            size_ids = [size.id for size in dish.sizes]
            if data.size_id is None:
                raise CannotAddError("Please choose a size")
            if data.size_id not in size_ids:
                raise CannotAddError("That size is not available for this dish")
        elif data.size_id is not None:
            raise CannotAddError("This dish has only one size")

        lines = self.cart_repo.get_lines(user_id)

        # Rule 4: one restaurant per cart. Another restaurant -> 409,
        # and the browser asks "Start a new cart?"
        if lines and lines[0].menu_item.restaurant_id != dish.restaurant_id:
            other = self.restaurant_repo.get_by_id(lines[0].menu_item.restaurant_id)
            raise OtherRestaurantError(f"Your cart has food from {other.name}. Start a new cart?")

        # Rule 5: the same dish in the same size is already in the cart -> add to its quantity.
        # (The same dish in a DIFFERENT size is a separate line.)
        for line in lines:
            if line.menu_item_id == data.menu_item_id and line.size_id == data.size_id:
                new_quantity = line.quantity + data.quantity
                if new_quantity > MAX_QUANTITY:
                    raise CannotAddError(f"You can order up to {MAX_QUANTITY} of one dish")
                line.quantity = new_quantity
                self.cart_repo.update(line)
                return self.get_cart(user_id)

        # Otherwise it's a new line
        self.cart_repo.add(CartItem(user_id=user_id, menu_item_id=data.menu_item_id,
                                    size_id=data.size_id, quantity=data.quantity))
        return self.get_cart(user_id)

    # PATCH: change the quantity of one line. 0 removes it.
    def change_quantity(self, user_id: int, line_id: int, quantity: int) -> CartOut:
        # Rule 6: the line must exist AND be in THIS customer's cart
        # (someone else's line id gets the same 404, so ids can't be guessed)
        line = self.cart_repo.get_by_id(line_id)
        if line is None or line.user_id != user_id:
            raise CartNotFoundError("Cart line not found")
        if quantity == 0:
            self.cart_repo.delete(line)
        else:
            line.quantity = quantity
            self.cart_repo.update(line)
        return self.get_cart(user_id)

    # DELETE one line (same as setting its quantity to 0)
    def remove_line(self, user_id: int, line_id: int) -> CartOut:
        return self.change_quantity(user_id, line_id, 0)

    # DELETE the whole cart (used when the customer says "Yes, start a new cart")
    def clear(self, user_id: int) -> None:
        self.cart_repo.clear(user_id)
