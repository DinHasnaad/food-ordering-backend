# location.py (schemas)
# The SHAPE of the location data sent back to the browser.

from pydantic import BaseModel


# Answer of GET /api/location/postcode?postcode=NW1 8AH
class LocationOut(BaseModel):
    postcode: str        # nicely formatted by postcodes.io, e.g. "NW1 8AH"
    latitude: float
    longitude: float


# NEW (#71): answer of GET /api/location/address and /api/location/reverse:
# the exact doorstep, from Ordnance Survey's address list
class AddressOut(BaseModel):
    address_line: str        # door number and street, e.g. "12 Camden High Street"
    city: str | None         # e.g. "London"
    postcode: str            # e.g. "NW1 0JH"
    latitude: float
    longitude: float
    formatted_address: str   # the full line, e.g. "12 Camden High Street, London, NW1 0JH"
    exact: bool = True       # False = OS was down, so only the postcode's area is known
