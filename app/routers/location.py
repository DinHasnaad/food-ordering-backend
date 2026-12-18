# location.py (routes)
# Postcode search for the Home page (#17). No login needed.

from fastapi import APIRouter, Depends, HTTPException

from app.circuit_breaker import CircuitBreaker
from app.config import settings
from app.os_places_client import AddressSearchDownError, OsPlacesClient
from app.postcode_client import PostcodeClient, PostcodeNotFoundError, PostcodeServiceDownError
from app.schemas.location import AddressOut, LocationOut
from app.services.location_service import AddressNotFoundError, LocationService, NoDoorNumberError

router = APIRouter(prefix="/api/location", tags=["Location"])

# ONE circuit breaker for the whole app, made once when the app starts.
# It must be shared by every request, otherwise it would forget the failures.
postcode_breaker = CircuitBreaker(failure_threshold=3, recovery_timeout=30)

# NEW (#71): a SEPARATE breaker for Ordnance Survey, so OS being down doesn't block postcodes.io
os_places_breaker = CircuitBreaker(failure_threshold=3, recovery_timeout=30)

SERVICE_DOWN_MESSAGE = "Postcode search isn't working right now. Please share your location instead."
# NEW (#71)
ADDRESS_DOWN_MESSAGE = "Address search isn't working right now. Please add your postcode at the end."


# Builds a LocationService with the real postcodes.io client and (NEW, #71) the real
# Ordnance Survey client, using the key from .env
def get_location_service() -> LocationService:
    return LocationService(PostcodeClient(postcode_breaker),
                           OsPlacesClient(os_places_breaker, settings.os_places_api_key))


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


# NEW (#71): GET /api/location/address?q=12 Camden High Street NW1 -> the exact doorstep
@router.get("/address", response_model=AddressOut)
def find_address(q: str, service: LocationService = Depends(get_location_service)):
    try:
        return service.find_address(q)
    except (AddressNotFoundError, PostcodeNotFoundError):
        raise HTTPException(status_code=404, detail="We couldn't find that address")
    except NoDoorNumberError as error:
        raise HTTPException(status_code=400, detail=str(error))
    except (AddressSearchDownError, PostcodeServiceDownError):
        raise HTTPException(status_code=503, detail=ADDRESS_DOWN_MESSAGE)


# NEW (#71): GET /api/location/reverse?lat=51.539&lng=-0.1426 -> the nearest real address
# ("Use my location", so the page never just says "your location")
@router.get("/reverse", response_model=AddressOut)
def reverse_address(lat: float, lng: float,
                    service: LocationService = Depends(get_location_service)):
    try:
        return service.address_at(lat, lng)
    except AddressNotFoundError:
        raise HTTPException(status_code=404, detail="We couldn't find an address there")
    except AddressSearchDownError:
        raise HTTPException(status_code=503, detail=ADDRESS_DOWN_MESSAGE)


# NEW (#71): GET /api/location/addresses?postcode=NW1 0JH -> every address on that postcode
@router.get("/addresses", response_model=list[AddressOut])
def addresses_on_postcode(postcode: str,
                          service: LocationService = Depends(get_location_service)):
    try:
        return service.addresses_on_postcode(postcode)
    except PostcodeNotFoundError:
        raise HTTPException(status_code=404, detail="Postcode not found")
    except AddressSearchDownError:
        raise HTTPException(status_code=503,
                            detail="The address list isn't working right now. "
                                   "Please type your full address instead.")
