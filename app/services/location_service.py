# location_service.py
# The RULES for turning what the customer typed into a location.
# It asks the PostcodeClient (postcodes.io) and never calls the internet itself.

import re

from app.postcode_client import PostcodeNotFoundError
from app.schemas.location import LocationOut

# A UK postcode without spaces is 5 to 7 letters/numbers, e.g. NW18AH or SW1A1AA
POSTCODE_PATTERN = re.compile(r"^[A-Z0-9]{5,7}$")


class LocationService:
    # The client is passed in, so a test can pass a fake one
    def __init__(self, postcode_client):
        self.postcode_client = postcode_client

    # Turn a postcode into a location (latitude, longitude)
    def find_postcode(self, postcode: str) -> LocationOut:
        # Rule 1: clean it up: capitals, no spaces ("nw1 8ah" -> "NW18AH")
        cleaned = postcode.replace(" ", "").upper()

        # Rule 2: if it can't be a postcode, say "Postcode not found"
        # straight away without asking postcodes.io
        if not POSTCODE_PATTERN.match(cleaned):
            raise PostcodeNotFoundError("Postcode not found")

        # Rule 3: ask postcodes.io (it raises PostcodeNotFoundError or PostcodeServiceDownError)
        latitude, longitude, nice_postcode = self.postcode_client.lookup(cleaned)
        return LocationOut(postcode=nice_postcode, latitude=latitude, longitude=longitude)

    # Up to 10 full postcodes that start with what the customer typed
    def suggest_postcodes(self, partial: str) -> list[str]:
        cleaned = partial.strip().upper()
        # Rule 4: fewer than 3 characters = too many matches, so send nothing
        if len(cleaned.replace(" ", "")) < 3:
            return []
        return self.postcode_client.autocomplete(cleaned)
