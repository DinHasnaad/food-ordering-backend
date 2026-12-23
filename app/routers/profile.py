# profile.py (routes)
# The logged-in customer's own profile. The user id always comes from the token,
# so people can only see and change THEIR OWN details.

from fastapi import APIRouter, Depends, HTTPException

from app.dependencies import get_current_user           # who is calling (401 if not logged in)
from app.csrf import verify_csrf                         # NEW (#12): 403 without a CSRF token
from app.routers.users import get_user_service           # reuse: builds UserService with the real repository
from app.schemas.user import UserOut, UserUpdate
from app.services.user_service import UserNotFoundError, UserService

router = APIRouter(prefix="/api/users", tags=["Profile"])


# GET /api/users/me -> show my profile
@router.get("/me", response_model=UserOut)
def view_profile(user: dict = Depends(get_current_user),
                 service: UserService = Depends(get_user_service)):
    try:
        return service.get_profile(user["id"])
    except UserNotFoundError as error:
        raise HTTPException(status_code=404, detail=str(error))   # 404 = not found


# PUT /api/users/me -> save changes to my profile
# A bad phone or a too-short name gets a 422 from Pydantic before this code runs
# NEW (#12): dependencies=[Depends(verify_csrf)] -> no valid X-CSRF-Token header = 403
@router.put("/me", response_model=UserOut, dependencies=[Depends(verify_csrf)])
def edit_profile(data: UserUpdate,
                 user: dict = Depends(get_current_user),
                 service: UserService = Depends(get_user_service)):
    try:
        return service.update_profile(user["id"], data)
    except UserNotFoundError as error:
        raise HTTPException(status_code=404, detail=str(error))