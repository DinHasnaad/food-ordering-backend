# order.py (schemas)
# The SHAPE of the data for checkout and orders (#41).

from datetime import datetime

from pydantic import BaseModel, Field, field_validator

from app.schemas.cart import CartOut


# What the Checkout page sends when the customer presses Place order
class DeliveryDetails(BaseModel):
    address_line: str = Field(min_length=3, max_length=200)
    city: str | None = Field(default=None, max_length=100)
    postcode: str = Field(min_length=5, max_length=8)
    phone: str = Field(pattern=r"^07\d{9}$")       # UK mobile: 07 + 9 digits (same rule as sign up)

    # "e1 6an " -> "E1 6AN" (same as the profile page)
    @field_validator("postcode")
    @classmethod
    def tidy_postcode(cls, value: str) -> str:
        return value.strip().upper()


# The price breakup shown on the Checkout page and saved on the order
class PriceBreakup(BaseModel):
    items_subtotal: float
    service_fee_percent: float      # e.g. 5.0
    service_fee: float
    delivery_fee: float
    surcharge: float                # 0 when switched off
    surcharge_label: str | None     # e.g. "Rain surcharge"; None when switched off
    total: float


# GET /api/checkout: everything the Checkout page needs before Place order
class CheckoutQuote(BaseModel):
    cart: CartOut
    breakup: PriceBreakup
    # Filled in from the customer's profile (#9), so they don't have to type it again.
    # None if the profile doesn't have it yet.
    address_line: str | None
    city: str | None
    postcode: str | None
    phone: str | None


# NEW (frontend #7): GET /api/checkout/estimate?postcode=... -> "Arrives in about 24 min",
# shown next to the Pay button BEFORE paying. Real minutes, worked out the same way as the
# countdown after paying (Rule 13 + Rule 18), so the promise and the countdown match.
class DeliveryEstimate(BaseModel):
    minutes: int                # longest prep + pickup + ride + buffer, e.g. 24
    miles: float | None         # distance to the postcode, None if it couldn't be looked up
    delivers: bool              # False = the postcode is outside the restaurant's area (Rule 16)


# One line of a placed order
class OrderItemOut(BaseModel):
    name: str
    size_name: str | None
    unit_price: float
    quantity: int
    line_total: float
    prep_minutes: int


# NEW (#54): the "How we worked it out" box under the countdown, in REAL minutes
# (demo speed only makes the clock run faster; the recipe stays the same)
class DeliveryWorking(BaseModel):
    longest_prep_dish: str          # e.g. "Chicken Shawarma Wrap"
    longest_prep_minutes: int       # e.g. 7
    pickup_minutes: int             # 5
    ride_miles: float | None        # e.g. 0.8; None = postcode couldn't be looked up
    ride_minutes: int               # 4 min per mile, at least 5 (10 if miles unknown)
    total_minutes: int              # prep + pickup + ride
    buffer_minutes: int             # NEW: 2, so we arrive a little early
    promise_minutes: int            # NEW: total + buffer = the time we promise


# A placed order
class OrderOut(BaseModel):
    id: int
    order_number: str               # e.g. "ST-10482"
    status: str                     # "pending" until paid (payment comes in part 2)
    restaurant_id: int
    restaurant_name: str
    items: list[OrderItemOut]
    breakup: PriceBreakup
    delivery_address_line: str
    delivery_city: str | None
    delivery_postcode: str
    phone: str
    created_at: datetime
    # NEW (#33, #54): payment and countdown
    payment_status: str | None = None              # "pending", "succeeded" or "failed"
    paid_at: datetime | None = None                # empty until paid
    estimated_delivery_at: datetime | None = None  # when the food should arrive
    promised_at: datetime | None = None            # NEW: the time shown to the customer (+ buffer)
    ready_at: datetime | None = None               # when the kitchen should be done
    pickup_at: datetime | None = None              # when the rider should collect it
    server_time: datetime | None = None            # the backend's clock right now
    working: DeliveryWorking | None = None         # NEW (#54): empty until paid
    # NEW (#34): cancel and refund
    can_cancel: bool = False                       # True = show the Cancel order button
    cancel_until: datetime | None = None           # the 2-minute window ends at this time
    cancelled_at: datetime | None = None           # empty = not cancelled


# NEW (#33): one line on the My orders page (the details come from GET /api/orders/{id})
class OrderSummary(BaseModel):
    id: int
    order_number: str
    restaurant_name: str
    created_at: datetime
    total: float
    status: str                                    # "pending", "paid", "preparing", ...
    payment_status: str | None                     # "failed" -> show "Payment failed"
    estimated_delivery_at: datetime | None
    promised_at: datetime | None = None   # NEW (#54): the time shown to the customer
    my_stars: int | None = None           # NEW (#38): my rating, None = not rated yet


# NEW (#34): what POST /api/orders/{id}/cancel sends back
class CancelOut(BaseModel):
    order_id: int
    order_number: str
    status: str                    # "cancelled"
    payment_status: str            # "refunded"
    refunded_amount: float         # the full order total, e.g. 13.02
    cancelled_at: datetime

# NEW (#41 part 2): what POST /api/orders sends back: the order PLUS the Stripe
# client secret, which lets Stripe's card box in the browser pay THIS order.
# It is only sent once, to the customer who placed the order.
class PlacedOrderOut(OrderOut):
    client_secret: str


# NEW (#35): one notification for an order, from MongoDB (the bell message on the order page)
class OrderNotificationOut(BaseModel):
    message: str
    created_at: datetime


# NEW (#35): one notification in the bell's list
class BellNotificationOut(BaseModel):
    order_id: int               # for the link to that order's page
    order_number: str           # e.g. "ST-10012"
    message: str
    read: bool
    created_at: datetime


# NEW (#35): GET /api/notifications -> the red number + the latest notifications
class BellOut(BaseModel):
    unread_count: int
    notifications: list[BellNotificationOut]


# NEW (#128): one point on the rider map, e.g. the restaurant or the customer's door
class MapPoint(BaseModel):
    lat: float
    lng: float
    label: str                      # shown next to the marker, e.g. "Wrap Rapid"


# NEW (#128): GET /api/orders/{id}/map -> everything the order page needs to draw the map.
# The browser works out where the rider is from pickup_at, estimated_delivery_at and
# server_time (the rider is simulated from the countdown times).
class OrderMapOut(BaseModel):
    order_id: int
    status: str
    restaurant: MapPoint
    customer: MapPoint | None       # None = no map (the postcode couldn't be found)
    route: list[list[float]]        # [[lat, lng], ...] along the streets; [] = not planned yet
    route_source: str | None        # "road" (real streets) / "straight" (fallback) / None
    route_miles: float | None
    pickup_at: datetime | None
    estimated_delivery_at: datetime | None
    server_time: datetime
