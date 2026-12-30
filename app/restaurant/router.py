# restaurant/router.py (#44, #45)
# The restaurant owner's own restaurants: /api/owner/restaurants
# NEW (#45): and their dishes: /api/owner/restaurants/{restaurant_id}/dishes
# NEW (#46): and the restaurant photo: /api/owner/restaurants/{restaurant_id}/photo...
# NEW (owner orders): and today's orders for their restaurants (read-only): /api/owner/orders
# require_role("restaurant_owner") -> a customer or admin gets 403 before any of this runs.
# Every route that changes data also needs the CSRF token (#12).

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.csrf import verify_csrf
from app.database import get_db
from app.dependencies import require_role
from app.photo_storage import PhotoStorageError, get_photo_storage   # NEW (#46)
from app.postcode_client import PostcodeClient
from app.repositories.order_repository import OrderRepository           # NEW (owner orders)
from app.repositories.restaurant_repository import RestaurantRepository
from app.routers.location import postcode_breaker      # the SAME circuit breaker as the postcode search
from app.restaurant.schemas import AvailabilityIn, DishIn, OwnerDishOut, OwnerRestaurantOut, RestaurantIn
from app.restaurant.schemas import PhotoSaveIn, PhotoUploadIn, PhotoUploadOut      # NEW (#46)
from app.restaurant.schemas import OwnerOrdersOut                                 # NEW (owner orders)
from app.restaurant.service import (BadPhotoError, BadPostcodeError, DishNotFoundError, NotYourRestaurantError,
                                    OwnerRestaurantNotFoundError, OwnerService, PhotosOffError,
                                    PostcodeLookupDownError)

router = APIRouter(prefix="/api/owner", tags=["Restaurant owner"])

owner_only = require_role("restaurant_owner")


def get_owner_service(db: Session = Depends(get_db)) -> OwnerService:
    # CHANGED (#46): + the S3 photo storage (None when S3_PHOTOS_BUCKET is empty in .env)
    # CHANGED (owner orders): + the order repository for the Orders tab
    return OwnerService(RestaurantRepository(db), PostcodeClient(postcode_breaker), get_photo_storage(),
                        order_repo=OrderRepository(db))


# Turns the service's errors into HTTP answers (shared by the routes below)
def to_http_error(error: Exception) -> HTTPException:
    if isinstance(error, NotYourRestaurantError):
        return HTTPException(status_code=403, detail=str(error))
    if isinstance(error, (OwnerRestaurantNotFoundError, DishNotFoundError)):   # CHANGED (#45)
        return HTTPException(status_code=404, detail=str(error))
    if isinstance(error, (BadPostcodeError, BadPhotoError)):     # CHANGED (#46): + BadPhotoError
        return HTTPException(status_code=400, detail=str(error))
    # PostcodeLookupDownError, PhotosOffError, PhotoStorageError
    return HTTPException(status_code=503, detail=str(error))


OWNER_ERRORS = (NotYourRestaurantError, OwnerRestaurantNotFoundError, BadPostcodeError, PostcodeLookupDownError,
                DishNotFoundError,      # NEW (#45)
                PhotosOffError, BadPhotoError, PhotoStorageError)   # NEW (#46)


# GET /api/owner/restaurants -> my restaurants with their status
@router.get("/restaurants", response_model=list[OwnerRestaurantOut])
def my_restaurants(user: dict = Depends(owner_only), service: OwnerService = Depends(get_owner_service)):
    # CHANGED (#46): .of() adds a fresh photo link to each restaurant
    return [OwnerRestaurantOut.of(r) for r in service.my_restaurants(user["id"])]


# POST /api/owner/restaurants -> add a restaurant (starts as "pending")
@router.post("/restaurants", response_model=OwnerRestaurantOut, status_code=201,
             dependencies=[Depends(verify_csrf)])
def add_restaurant(data: RestaurantIn, user: dict = Depends(owner_only),
                   service: OwnerService = Depends(get_owner_service)):
    try:
        return OwnerRestaurantOut.of(service.add_restaurant(user["id"], data))
    except OWNER_ERRORS as error:
        raise to_http_error(error)


# PUT /api/owner/restaurants/{id} -> edit my restaurant (goes back to "pending")
@router.put("/restaurants/{restaurant_id}", response_model=OwnerRestaurantOut,
            dependencies=[Depends(verify_csrf)])
def edit_restaurant(restaurant_id: int, data: RestaurantIn, user: dict = Depends(owner_only),
                    service: OwnerService = Depends(get_owner_service)):
    try:
        return OwnerRestaurantOut.of(service.edit_restaurant(user["id"], restaurant_id, data))
    except OWNER_ERRORS as error:
        raise to_http_error(error)


# DELETE /api/owner/restaurants/{id} -> take my restaurant off SnackTrack. 204 = done, nothing to send back
@router.delete("/restaurants/{restaurant_id}", status_code=204, dependencies=[Depends(verify_csrf)])
def remove_restaurant(restaurant_id: int, user: dict = Depends(owner_only),
                      service: OwnerService = Depends(get_owner_service)):
    try:
        service.remove_restaurant(user["id"], restaurant_id)
    except OWNER_ERRORS as error:
        raise to_http_error(error)


# ---------- NEW (#45): dishes ----------

# GET /api/owner/restaurants/{id}/dishes -> the dishes of my restaurant, with their status
@router.get("/restaurants/{restaurant_id}/dishes", response_model=list[OwnerDishOut])
def my_dishes(restaurant_id: int, user: dict = Depends(owner_only),
              service: OwnerService = Depends(get_owner_service)):
    try:
        return service.my_dishes(user["id"], restaurant_id)
    except OWNER_ERRORS as error:
        raise to_http_error(error)


# POST /api/owner/restaurants/{id}/dishes -> add a dish (starts as "pending")
@router.post("/restaurants/{restaurant_id}/dishes", response_model=OwnerDishOut, status_code=201,
             dependencies=[Depends(verify_csrf)])
def add_dish(restaurant_id: int, data: DishIn, user: dict = Depends(owner_only),
             service: OwnerService = Depends(get_owner_service)):
    try:
        return service.add_dish(user["id"], restaurant_id, data)
    except OWNER_ERRORS as error:
        raise to_http_error(error)


# PUT /api/owner/restaurants/{id}/dishes/{dish_id} -> edit a dish (goes back to "pending")
@router.put("/restaurants/{restaurant_id}/dishes/{dish_id}", response_model=OwnerDishOut,
            dependencies=[Depends(verify_csrf)])
def edit_dish(restaurant_id: int, dish_id: int, data: DishIn, user: dict = Depends(owner_only),
              service: OwnerService = Depends(get_owner_service)):
    try:
        return service.edit_dish(user["id"], restaurant_id, dish_id, data)
    except OWNER_ERRORS as error:
        raise to_http_error(error)


# PATCH /api/owner/restaurants/{id}/dishes/{dish_id}/availability -> sold out / back in stock
# PATCH (not PUT) = change ONE field only. The status stays the same (Rule 11).
@router.patch("/restaurants/{restaurant_id}/dishes/{dish_id}/availability", response_model=OwnerDishOut,
              dependencies=[Depends(verify_csrf)])
def set_availability(restaurant_id: int, dish_id: int, data: AvailabilityIn, user: dict = Depends(owner_only),
                     service: OwnerService = Depends(get_owner_service)):
    try:
        return service.set_availability(user["id"], restaurant_id, dish_id, data.is_available)
    except OWNER_ERRORS as error:
        raise to_http_error(error)


# DELETE /api/owner/restaurants/{id}/dishes/{dish_id} -> take the dish off the menu (204)
@router.delete("/restaurants/{restaurant_id}/dishes/{dish_id}", status_code=204,
               dependencies=[Depends(verify_csrf)])
def remove_dish(restaurant_id: int, dish_id: int, user: dict = Depends(owner_only),
                service: OwnerService = Depends(get_owner_service)):
    try:
        service.remove_dish(user["id"], restaurant_id, dish_id)
    except OWNER_ERRORS as error:
        raise to_http_error(error)


# ---------- NEW (#46): the restaurant photo (2 steps) ----------

# Step 1: POST /api/owner/restaurants/{id}/photo-upload  {"content_type": "image/png", "size_bytes": 81234}
# -> a pre-signed S3 upload (url + fields + key). The browser then sends the file STRAIGHT to S3.
@router.post("/restaurants/{restaurant_id}/photo-upload", response_model=PhotoUploadOut,
             dependencies=[Depends(verify_csrf)])
def photo_upload(restaurant_id: int, data: PhotoUploadIn, user: dict = Depends(owner_only),
                 service: OwnerService = Depends(get_owner_service)):
    try:
        return service.photo_upload(user["id"], restaurant_id, data.content_type)
    except OWNER_ERRORS as error:
        raise to_http_error(error)


# Step 2: PUT /api/owner/restaurants/{id}/photo  {"key": "restaurants/12/3f9a...jpg"}
# -> "the upload worked, use this photo". The restaurant goes back to "pending" for the admin.
@router.put("/restaurants/{restaurant_id}/photo", response_model=OwnerRestaurantOut,
            dependencies=[Depends(verify_csrf)])
def save_photo(restaurant_id: int, data: PhotoSaveIn, user: dict = Depends(owner_only),
               service: OwnerService = Depends(get_owner_service)):
    try:
        return OwnerRestaurantOut.of(service.save_photo(user["id"], restaurant_id, data.key))
    except OWNER_ERRORS as error:
        raise to_http_error(error)


# NEW (owner orders): GET /api/owner/orders            -> today's orders for all my restaurants
#                     GET /api/owner/orders?restaurant_id=12 -> only that restaurant's
# Read-only (a GET), so no CSRF token needed.
@router.get("/orders", response_model=OwnerOrdersOut)
def my_orders(restaurant_id: int | None = None, user: dict = Depends(owner_only),
              service: OwnerService = Depends(get_owner_service)):
    try:
        return service.my_orders(user["id"], restaurant_id)
    except OWNER_ERRORS as error:
        raise to_http_error(error)
