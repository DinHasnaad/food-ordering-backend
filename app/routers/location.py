# location.py (routes)
# Postcode search for the Home page (#17). No login needed.

from fastapi import APIRouter, Depends, HTTPException

from app.circuit_breaker import CircuitBreaker
from app.postcode_client import PostcodeClient, PostcodeNotFoundError, PostcodeServiceDownError
from app.schemas.location import LocationOut
from app.services.location_service import LocationService

router = APIRouter(prefix="/api/location", tags=["Location"])

# ONE circuit breaker for the whole app, made once when the app starts.
# It must be shared by every request, otherwise it would forget the failures.
postcode_breaker = CircuitBreaker(failure_threshold=3, recovery_timeout=30)

SERVICE_DOWN_MESSAGE = "Postcode search isn't working right now. Please share your location instead."


# Builds a LocationService with the real postcodes.io client.
def get_location_service() -> LocationService:
    return LocationService(PostcodeClient(postcode_breaker))


# GET /api/location/postcode?postcode=NW1 8AH -> {"postcode": "NW1 8AH", "latitude": ..., "longitude": ...}
@router.get("/postcode", response_model=LocationOut)
def find_postcode(postcode: str, service: LocationService = Depends(get_location_service)):
    try:
        return service.find_postcode(postcode)
    except PostcodeNotFoundError as error:
        raise HTTPException(status_code=404, detail=str(error))           # 404 = not found
    except PostcodeServiceDownError:
        raise HTTPException(status_code=503, detail=SERVICE_DOWN_MESSAGE)  # 503 = service unavailable


# GET /api/location/postcode-suggestions?q=NW1 8 -> ["NW1 8AA", "NW1 8AB", ...] (up to 10)
@router.get("/postcode-suggestions", response_model=list[str])
def postcode_suggestions(q: str, service: LocationService = Depends(get_location_service)):
    try:
        return service.suggest_postcodes(q)
    except PostcodeServiceDownError:
        return []   # suggestions are only a help: if postcodes.io is down, show none
