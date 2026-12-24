# admin/router.py (#47)
# The admin checks new and changed restaurants and dishes: /api/admin/...
# require_role("admin") -> an owner or customer gets 403 before any of this runs.
# Every route that changes data also needs the CSRF token (#12).

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.admin.schemas import PendingOut, RejectIn, ReviewOut
from app.admin.service import AdminService, NotPendingError, ReviewNotFoundError
from app.csrf import verify_csrf
from app.database import get_db
from app.dependencies import require_role
from app.repositories.restaurant_repository import RestaurantRepository

router = APIRouter(prefix="/api/admin", tags=["Admin"])

admin_only = require_role("admin")


def get_admin_service(db: Session = Depends(get_db)) -> AdminService:
    return AdminService(RestaurantRepository(db))


# Turns the service's errors into HTTP answers (shared by the routes below)
def to_http_error(error: Exception) -> HTTPException:
    if isinstance(error, ReviewNotFoundError):
        return HTTPException(status_code=404, detail=str(error))
    return HTTPException(status_code=409, detail=str(error))       # NotPendingError


ADMIN_ERRORS = (ReviewNotFoundError, NotPendingError)


# GET /api/admin/pending -> everything waiting for the admin (restaurants and dishes)
@router.get("/pending", response_model=PendingOut)
def pending(user: dict = Depends(admin_only), service: AdminService = Depends(get_admin_service)):
    return service.pending()


# POST /api/admin/restaurants/{id}/approve -> the restaurant goes live
@router.post("/restaurants/{restaurant_id}/approve", response_model=ReviewOut,
             dependencies=[Depends(verify_csrf)])
def approve_restaurant(restaurant_id: int, user: dict = Depends(admin_only),
                       service: AdminService = Depends(get_admin_service)):
    try:
        return service.approve_restaurant(restaurant_id)
    except ADMIN_ERRORS as error:
        raise to_http_error(error)


# POST /api/admin/restaurants/{id}/reject  body {"reason": "..."} -> the owner sees the reason
@router.post("/restaurants/{restaurant_id}/reject", response_model=ReviewOut,
             dependencies=[Depends(verify_csrf)])
def reject_restaurant(restaurant_id: int, data: RejectIn, user: dict = Depends(admin_only),
                      service: AdminService = Depends(get_admin_service)):
    try:
        return service.reject_restaurant(restaurant_id, data.reason)
    except ADMIN_ERRORS as error:
        raise to_http_error(error)


# POST /api/admin/dishes/{id}/approve -> the dish goes on the menu
@router.post("/dishes/{dish_id}/approve", response_model=ReviewOut, dependencies=[Depends(verify_csrf)])
def approve_dish(dish_id: int, user: dict = Depends(admin_only),
                 service: AdminService = Depends(get_admin_service)):
    try:
        return service.approve_dish(dish_id)
    except ADMIN_ERRORS as error:
        raise to_http_error(error)


# POST /api/admin/dishes/{id}/reject  body {"reason": "..."}
@router.post("/dishes/{dish_id}/reject", response_model=ReviewOut, dependencies=[Depends(verify_csrf)])
def reject_dish(dish_id: int, data: RejectIn, user: dict = Depends(admin_only),
                service: AdminService = Depends(get_admin_service)):
    try:
        return service.reject_dish(dish_id, data.reason)
    except ADMIN_ERRORS as error:
        raise to_http_error(error)
