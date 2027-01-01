# restaurants.py (routes)
# Browsing restaurants. No login needed: guests can look at menus,
# they only log in when they want to order.

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.database import get_db
from app.repositories.restaurant_repository import RestaurantRepository
from app.repositories.rating_repository import RatingRepository   # NEW (#38)
from app.repositories.platform_settings_repository import PlatformSettingsRepository   # NEW (#48)
from app.schemas.restaurant import RestaurantCard, RestaurantMenu, SearchResult
from app.schemas.restaurant import ReadyFastDish   # NEW (#42)
from app.services.restaurant_service import RestaurantNotFoundError, RestaurantService, UnknownAllergenError
from app.services.restaurant_service import UnknownFilterError   # NEW (#37)

router = APIRouter(prefix="/api/restaurants", tags=["Restaurants"])


# Builds a RestaurantService with the real repository (and a real database session).
# FastAPI calls this for every request because of Depends(...) below.
def get_restaurant_service(db: Session = Depends(get_db)) -> RestaurantService:
    # NEW (#38): + RatingRepository for the average stars on tiles and menus
    # NEW (#48): + PlatformSettingsRepository for the admin's delivery fee
    return RestaurantService(RestaurantRepository(db), RatingRepository(db), PlatformSettingsRepository(db))


# GET /api/restaurants/1/menu -> the menu of restaurant 1, grouped into sections
# NEW (#55): GET /api/restaurants/1/menu?free_from=peanuts,milk -> hides dishes with peanuts or milk
# NEW (#37): GET /api/restaurants/1/menu?diet=non_veg&halal=halal -> only halal non-veg dishes
# NEW (menu header): &lat=..&lng=.. adds distance_miles ("0.8 mi away"); both optional
@router.get("/{restaurant_id}/menu", response_model=RestaurantMenu)
def view_menu(restaurant_id: int, free_from: str | None = None,
              diet: str | None = None, halal: str | None = None,
              lat: float | None = None, lng: float | None = None,
              service: RestaurantService = Depends(get_restaurant_service)):
    # "peanuts, milk" -> ["peanuts", "milk"] (split at the commas, trim spaces, lower case)
    names = []
    if free_from:
        names = [name.strip().lower() for name in free_from.split(",")]
    try:
        return service.get_menu(restaurant_id, free_from=names, diet=diet, halal=halal,
                                latitude=lat, longitude=lng)
    except RestaurantNotFoundError as error:
        raise HTTPException(status_code=404, detail=str(error))   # 404 = not found
    except UnknownAllergenError as error:
        raise HTTPException(status_code=400, detail=str(error))   # NEW: 400 = bad request
    except UnknownFilterError as error:
        raise HTTPException(status_code=400, detail=str(error))   # NEW (#37): 400 = bad request


# GET /api/restaurants -> every restaurant as a card, open ones first
# NEW (#17): GET /api/restaurants?lat=51.54&lng=-0.14 -> only restaurants that
# deliver to that location, nearest first, each with distance_miles.
# lat and lng are optional ("= None"), so the old address still works.
# "" = the prefix on its own, so the address is just /api/restaurants
# NEW (home diet filters): GET /api/restaurants?diet=veg (or diet=non_veg) -> only
# restaurants with at least one such dish (Rule 22). A wrong value -> 400.
# NEW (halal buttons): &halal=halal (or halal=non_halal) works the same way (Rule 25),
# and both together keep restaurants that pass both (Rule 26).
@router.get("", response_model=list[RestaurantCard])
def list_restaurants(lat: float | None = None, lng: float | None = None,
                     diet: str | None = None, halal: str | None = None,
                     service: RestaurantService = Depends(get_restaurant_service)):
    try:
        return service.list_restaurants(latitude=lat, longitude=lng, diet=diet, halal=halal)
    except UnknownFilterError as error:
        raise HTTPException(status_code=400, detail=str(error))   # 400 = bad request


# NEW (#36): GET /api/restaurants/search?q=pizza -> restaurants matching "pizza",
# with the dishes that matched. Add &lat=..&lng=.. to keep only those that deliver to me.
# No login needed (guests can search too). An empty list = nothing found.
@router.get("/search", response_model=list[SearchResult])
def search_restaurants(q: str, lat: float | None = None, lng: float | None = None,
                       service: RestaurantService = Depends(get_restaurant_service)):
    return service.search(q, latitude=lat, longitude=lng)


# NEW (#42): GET /api/restaurants/ready-fast?lat=..&lng=.. -> up to 5 dishes with the
# shortest prep time, one per open restaurant that delivers to me (Home page row).
# No login needed. lat and lng are optional, like the restaurant list.
@router.get("/ready-fast", response_model=list[ReadyFastDish])
def ready_fast(lat: float | None = None, lng: float | None = None,
               service: RestaurantService = Depends(get_restaurant_service)):
    return service.ready_fast(latitude=lat, longitude=lng)
