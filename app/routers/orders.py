# orders.py (routes)
# Checkout and orders (#41). Every route needs a login,
# and the user id always comes from the token.

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.database import get_db
from app.dependencies import get_current_user
from app.repositories.cart_repository import CartRepository
from app.repositories.order_repository import OrderRepository
from app.repositories.platform_settings_repository import PlatformSettingsRepository
from app.repositories.restaurant_repository import RestaurantRepository
from app.repositories.user_repository import UserRepository
from app.schemas.order import CheckoutQuote, DeliveryDetails, OrderOut
from app.services.checkout_service import CheckoutError, CheckoutService

router = APIRouter(prefix="/api", tags=["Checkout and orders"])


# Builds a CheckoutService with all the real repositories, sharing ONE database session
# (that is what lets the order and its lines go into the same transaction)
def get_checkout_service(db: Session = Depends(get_db)) -> CheckoutService:
    return CheckoutService(CartRepository(db), RestaurantRepository(db), OrderRepository(db),
                           PlatformSettingsRepository(db), UserRepository(db))


# GET /api/checkout -> the cart, the price breakup and my saved address and phone
@router.get("/checkout", response_model=CheckoutQuote)
def view_checkout(user: dict = Depends(get_current_user),
                  service: CheckoutService = Depends(get_checkout_service)):
    try:
        return service.get_quote(user["id"])
    except CheckoutError as error:
        raise HTTPException(status_code=400, detail=str(error))


# POST /api/orders -> place the order (201 = created). A bad phone or postcode gets a 422.
@router.post("/orders", response_model=OrderOut, status_code=201)
def place_order(details: DeliveryDetails,
                user: dict = Depends(get_current_user),
                service: CheckoutService = Depends(get_checkout_service)):
    try:
        return service.place_order(user["id"], details)
    except CheckoutError as error:
        raise HTTPException(status_code=400, detail=str(error))
