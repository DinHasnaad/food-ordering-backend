# ratings.py (routes) (#38)
#   POST /api/orders/{id}/rating       -> rate my delivered order (201)
#   GET  /api/orders/{id}/rating       -> my rating for that order, or null
#   GET  /api/restaurants/{id}/ratings -> average, count and the 5-to-1 star bars (no login)

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.database import get_db
from app.dependencies import get_current_user
from app.repositories.order_repository import OrderRepository
from app.repositories.rating_repository import RatingRepository
from app.schemas.rating import RatingIn, RatingOut, RestaurantRatings
from app.services.rating_service import (AlreadyRatedError, NotDeliveredError,
                                         OrderNotFoundError, RatingService)

router = APIRouter(prefix="/api", tags=["Ratings"])


def get_rating_service(db: Session = Depends(get_db)) -> RatingService:
    return RatingService(OrderRepository(db), RatingRepository(db))


@router.post("/orders/{order_id}/rating", response_model=RatingOut, status_code=201)
def rate_order(order_id: int, data: RatingIn, user: dict = Depends(get_current_user),
               service: RatingService = Depends(get_rating_service)):
    try:
        return service.rate_order(user["id"], order_id, data)
    except OrderNotFoundError as error:
        raise HTTPException(status_code=404, detail=str(error))
    except NotDeliveredError as error:
        raise HTTPException(status_code=400, detail=str(error))
    except AlreadyRatedError as error:
        raise HTTPException(status_code=409, detail=str(error))   # 409 Conflict


@router.get("/orders/{order_id}/rating", response_model=RatingOut | None)
def my_rating(order_id: int, user: dict = Depends(get_current_user),
              service: RatingService = Depends(get_rating_service)):
    try:
        return service.my_rating(user["id"], order_id)
    except OrderNotFoundError as error:
        raise HTTPException(status_code=404, detail=str(error))


@router.get("/restaurants/{restaurant_id}/ratings", response_model=RestaurantRatings)
def restaurant_ratings(restaurant_id: int,
                       service: RatingService = Depends(get_rating_service)):
    return service.restaurant_ratings(restaurant_id)
