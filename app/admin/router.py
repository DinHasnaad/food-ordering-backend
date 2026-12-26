# admin/router.py (#47)
# The admin checks new and changed restaurants and dishes: /api/admin/...
# require_role("admin") -> an owner or customer gets 403 before any of this runs.
# Every route that changes data also needs the CSRF token (#12).
# NEW (#48): GET / PUT /api/admin/settings = the platform fees.
# NEW (#105 step 44): GET /api/admin/system-health = the System health page.

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.admin.schemas import PendingOut, RejectIn, ReviewOut
from app.admin.schemas import SettingsIn, SettingsOut   # NEW (#48)
from app.admin.schemas import SystemHealthOut           # NEW (step 44)
from app.admin.system_health import SystemHealthService  # NEW (step 44)
from app.health import real_checks                      # NEW (step 44)
from app.admin.service import AdminService, NotPendingError, ReviewNotFoundError
from app.csrf import verify_csrf
from app.database import get_db
from app.dependencies import require_role
from app.repositories.restaurant_repository import RestaurantRepository
from app.repositories.platform_settings_repository import PlatformSettingsRepository   # NEW (#48)

router = APIRouter(prefix="/api/admin", tags=["Admin"])

admin_only = require_role("admin")


def get_admin_service(db: Session = Depends(get_db)) -> AdminService:
    # CHANGED (#48): + the platform_settings repository
    return AdminService(RestaurantRepository(db), PlatformSettingsRepository(db))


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


# ---------- NEW (#48): platform fees ----------

# GET /api/admin/settings -> the markup %, delivery fee and surcharge as saved now
@router.get("/settings", response_model=SettingsOut)
def get_settings(user: dict = Depends(admin_only), service: AdminService = Depends(get_admin_service)):
    return service.get_settings()


# PUT /api/admin/settings  body {"service_fee_percent": 8, "delivery_fee": 1.99, ...}
# A value outside the limits (e.g. markup 60 or a negative fee) -> 422 from SettingsIn
@router.put("/settings", response_model=SettingsOut, dependencies=[Depends(verify_csrf)])
def update_settings(data: SettingsIn, user: dict = Depends(admin_only),
                    service: AdminService = Depends(get_admin_service)):
    return service.update_settings(data)


# NEW (step 44): the real health checks; the tests replace this with fakes
def get_system_health_service() -> SystemHealthService:
    return SystemHealthService(real_checks())


# GET /api/admin/system-health -> every service up/down, the numbers, and what to do.
# Admins only: it shows how the shop is doing. Read only, so no CSRF token needed.
@router.get("/system-health", response_model=SystemHealthOut)
def system_health(user: dict = Depends(admin_only),
                  service: SystemHealthService = Depends(get_system_health_service)):
    return service.report()
