# location.py (schemas)
# The SHAPE of the location data sent back to the browser.

from pydantic import BaseModel


# Answer of GET /api/location/postcode?postcode=NW1 8AH
class LocationOut(BaseModel):
    postcode: str        # nicely formatted by postcodes.io, e.g. "NW1 8AH"
    latitude: float
    longitude: float
