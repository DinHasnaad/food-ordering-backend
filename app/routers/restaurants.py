# restaurants.py (routes)
# Browsing restaurants. No login needed: guests can look at menus,
# they only log in when they want to order.

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.database import get_db
from app.repositories.restaurant_repository import RestaurantRepository
from app.schemas.restaurant import RestaurantMenu
from app.services.restaurant_service import RestaurantNotFoundError, RestaurantService

router = APIRouter(prefix="/api/restaurants", tags=["Restaurants"])


# Builds a RestaurantService with the real repository (and a real database session).
# FastAPI calls this for every request because of Depends(...) below.
def get_restaurant_service(db: Session = Depends(get_db)) -> RestaurantService:
    return RestaurantService(RestaurantRepository(db))


# GET /api/restaurants/1/menu -> the menu of restaurant 1, grouped into sections
@router.get("/{restaurant_id}/menu", response_model=RestaurantMenu)
def view_menu(restaurant_id: int,
              service: RestaurantService = Depends(get_restaurant_service)):
    try:
        return service.get_menu(restaurant_id)
    except RestaurantNotFoundError as error:
        raise HTTPException(status_code=404, detail=str(error))   # 404 = not found
