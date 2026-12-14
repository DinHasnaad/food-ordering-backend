# cart.py (routes)
# The logged-in customer's cart (#15). Every route needs a login,
# and the user id always comes from the token, so people only see THEIR OWN cart.

from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy.orm import Session

from app.database import get_db
from app.dependencies import get_current_user
from app.repositories.cart_repository import CartRepository
from app.repositories.restaurant_repository import RestaurantRepository
from app.schemas.cart import CartAdd, CartOut, CartQuantity
from app.services.cart_service import (CannotAddError, CartNotFoundError, CartService,
                                       OtherRestaurantError)

router = APIRouter(prefix="/api/cart", tags=["Cart"])


# Builds a CartService with the two real repositories (sharing one database session)
def get_cart_service(db: Session = Depends(get_db)) -> CartService:
    return CartService(CartRepository(db), RestaurantRepository(db))


# Turns the service's errors into HTTP answers, so each route stays short
def to_http_error(error: Exception) -> HTTPException:
    if isinstance(error, CartNotFoundError):
        return HTTPException(status_code=404, detail=str(error))   # 404 = not found
    if isinstance(error, OtherRestaurantError):
        return HTTPException(status_code=409, detail=str(error))   # 409 = conflict
    return HTTPException(status_code=400, detail=str(error))       # 400 = bad request


# GET /api/cart -> my cart
@router.get("", response_model=CartOut)
def view_cart(user: dict = Depends(get_current_user),
              service: CartService = Depends(get_cart_service)):
    return service.get_cart(user["id"])


# POST /api/cart/items -> add a dish (201 = created)
@router.post("/items", response_model=CartOut, status_code=201)
def add_to_cart(data: CartAdd,
                user: dict = Depends(get_current_user),
                service: CartService = Depends(get_cart_service)):
    try:
        return service.add_item(user["id"], data)
    except (CartNotFoundError, CannotAddError, OtherRestaurantError) as error:
        raise to_http_error(error)


# PATCH /api/cart/items/5 -> change the quantity of line 5 (0 removes it)
@router.patch("/items/{line_id}", response_model=CartOut)
def change_quantity(line_id: int, data: CartQuantity,
                    user: dict = Depends(get_current_user),
                    service: CartService = Depends(get_cart_service)):
    try:
        return service.change_quantity(user["id"], line_id, data.quantity)
    except CartNotFoundError as error:
        raise to_http_error(error)


# DELETE /api/cart/items/5 -> remove line 5
@router.delete("/items/{line_id}", response_model=CartOut)
def remove_line(line_id: int,
                user: dict = Depends(get_current_user),
                service: CartService = Depends(get_cart_service)):
    try:
        return service.remove_line(user["id"], line_id)
    except CartNotFoundError as error:
        raise to_http_error(error)


# DELETE /api/cart -> empty my whole cart (204 = done, nothing to send back)
@router.delete("", status_code=204)
def empty_cart(user: dict = Depends(get_current_user),
               service: CartService = Depends(get_cart_service)):
    service.clear(user["id"])
    return Response(status_code=204)
