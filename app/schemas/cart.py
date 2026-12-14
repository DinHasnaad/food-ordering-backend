# cart.py (schemas)
# The SHAPE of the data the cart endpoints receive and send back.

from pydantic import BaseModel, Field

from app.models.cart_item import MAX_QUANTITY


# What the browser sends to add a dish: POST /api/cart/items
class CartAdd(BaseModel):
    menu_item_id: int
    size_id: int | None = None      # needed only when the dish has sizes (#53)
    # Field(1, ge=1, le=20): default 1, must be 1 or more ("ge" = greater or equal)
    # and 20 or less ("le" = less or equal). Pydantic sends a 422 otherwise.
    quantity: int = Field(1, ge=1, le=MAX_QUANTITY)


# What the browser sends to change a quantity: PATCH /api/cart/items/{id}
# 0 is allowed here: it means "remove this line".
class CartQuantity(BaseModel):
    quantity: int = Field(ge=0, le=MAX_QUANTITY)


# One line in the cart, e.g. "Berry Blast Smoothie, Large  x2  £10.98"
class CartLineOut(BaseModel):
    id: int                       # the cart line's id (used to change or remove it)
    menu_item_id: int
    name: str                     # dish name
    size_id: int | None
    size_name: str | None         # e.g. "Large"; None if the dish has no sizes
    photo_url: str | None
    unit_price: float             # price of ONE, e.g. 5.49
    quantity: int
    line_total: float             # unit_price x quantity


# The whole cart
class CartOut(BaseModel):
    restaurant_id: int | None     # None when the cart is empty
    restaurant_name: str | None
    lines: list[CartLineOut]
    item_count: int               # total number of items (for the navbar badge)
    total: float                  # sum of all line totals (fees are added at checkout, #41)
