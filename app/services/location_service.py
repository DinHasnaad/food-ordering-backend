# location_service.py
# The RULES for turning what the customer typed into a location.
# It asks the PostcodeClient (postcodes.io) and, NEW (#71), the OsPlacesClient
# (Ordnance Survey) and never calls the internet itself.
#
# NEW (#71) rules for a full address:
# Rule 5: fewer than 5 characters can't be an address: "not found" without asking OS
# Rule 6: the address must have a DOOR NUMBER (or a building/flat name) that the customer
#         typed; otherwise they are asked to add it, so the rider knows the doorstep
# Rule 7: OS gives a match score from 0 to 1; below 0.7 the best match is too unsure,
#         so we say "not found" rather than send food to the wrong house
# Rule 8: if OS is down, fall back to the postcode in what they typed (postcodes.io):
#         the app keeps working, only less exact (exact = False)
# Rule 9: "Use my location" turns the map point into the nearest real address
# Rule 10: a postcode lists EVERY address on it, in OS's order, for the customer
#          to pick their door; capitals are turned into normal case ("CAMDEN" -> "Camden")

import re

from app.os_places_client import AddressSearchDownError
from app.postcode_client import PostcodeNotFoundError
from app.schemas.location import AddressOut, LocationOut

# A UK postcode without spaces is 5 to 7 letters/numbers, e.g. NW18AH or SW1A1AA
POSTCODE_PATTERN = re.compile(r"^[A-Z0-9]{5,7}$")

# NEW (#71): a full UK postcode at the END of what was typed, e.g. "... Street NW1 0JH"
POSTCODE_AT_END = re.compile(r"([A-Z]{1,2}[0-9][A-Z0-9]? ?[0-9][A-Z]{2})\s*$", re.IGNORECASE)

# NEW (#71) Rule 7: the lowest OS match score we trust
MIN_MATCH = 0.7


# NEW (#71): no address matches what was typed (router: 404)
class AddressNotFoundError(Exception):
    pass


# NEW (#71): when an address has no door number (Rule 6). The router sends a 400.
class NoDoorNumberError(Exception):
    pass


# NEW (#71) Rule 10: OS writes everything in CAPITALS. "CAMDEN HIGH STREET" -> "Camden High Street"
def tidy(text: str | None) -> str | None:
    return text.title() if text else None


# NEW (#71) Rule 10: one OS Places record -> AddressOut.
# The door is the flat ("FLAT 3"), the building name ("ALBERT HOUSE") and/or the number ("12").
def os_to_address(record: dict) -> AddressOut:
    street = tidy(record.get("DEPENDENT_THOROUGHFARE_NAME") or record.get("THOROUGHFARE_NAME"))
    number = record.get("BUILDING_NUMBER")
    parts = [tidy(record.get("ORGANISATION_NAME")), tidy(record.get("SUB_BUILDING_NAME")),
             tidy(record.get("BUILDING_NAME")),
             f"{number} {street}" if number and street else (street if not number else number)]
    address_line = ", ".join(part for part in parts if part)   # skips the empty ones
    postcode = record["POSTCODE"]
    city = tidy(record.get("POST_TOWN"))
    return AddressOut(address_line=address_line, city=city, postcode=postcode,
                      latitude=record["LAT"], longitude=record["LNG"],
                      formatted_address=f"{address_line}, {city}, {postcode}")


# NEW (#71) Rule 6: did the customer type the door? Either a number ("12", "3a")
# or the building/flat/business name that OS found (e.g. "Albert House").
# The postcode is taken off first, because "NW1 0JH" has numbers too.
def door_was_typed(text: str, record: dict) -> bool:
    without_postcode = POSTCODE_AT_END.sub("", text)
    if any(character.isdigit() for character in without_postcode):
        return True
    names = [record.get("BUILDING_NAME"), record.get("SUB_BUILDING_NAME"),
             record.get("ORGANISATION_NAME")]
    return any(name and name.lower() in text.lower() for name in names)


class LocationService:
    # The clients are passed in, so a test can pass fake ones.
    # NEW (#71): os_places_client = Ordnance Survey; None = address search switched off
    # (most tests)
    def __init__(self, postcode_client, os_places_client=None):
        self.postcode_client = postcode_client
        self.os_places_client = os_places_client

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

    # NEW (#71): "12 Camden High Street NW1" -> the exact doorstep (Rules 5-8)
    def find_address(self, text: str) -> AddressOut:
        text = " ".join(text.split())            # tidy spaces: "  12  Camden " -> "12 Camden"
        if len(text) < 5:                         # Rule 5
            raise AddressNotFoundError("We couldn't find that address")
        try:
            if self.os_places_client is None:
                raise AddressSearchDownError("Address search is switched off")
            records = self.os_places_client.find(text)
        except AddressSearchDownError:
            return self.postcode_only(text)                             # Rule 8
        if not records or records[0].get("MATCH", 0) < MIN_MATCH:      # Rule 7
            raise AddressNotFoundError("We couldn't find that address")
        best = records[0]
        if not door_was_typed(text, best):                              # Rule 6
            raise NoDoorNumberError("Please add your door number, e.g. 12 Camden High Street")
        return os_to_address(best)

    # Rule 8: OS is down -> use the postcode at the end of what they typed.
    # No postcode there -> we can't help, so say the search is down (router: 503).
    def postcode_only(self, text: str) -> AddressOut:
        match = POSTCODE_AT_END.search(text)
        if match is None:
            raise AddressSearchDownError("Address search is down and no postcode was typed")
        location = self.find_postcode(match.group(1))
        street = text[:match.start()].strip(" ,")      # what they typed before the postcode
        return AddressOut(address_line=street or location.postcode, city=None,
                          postcode=location.postcode, latitude=location.latitude,
                          longitude=location.longitude,
                          formatted_address=f"{street}, {location.postcode}" if street
                          else location.postcode,
                          exact=False)

    # NEW (#71) Rule 9: "Use my location": map point -> the nearest real address
    def address_at(self, latitude: float, longitude: float) -> AddressOut:
        if self.os_places_client is None:
            raise AddressSearchDownError("Address search is switched off")
        records = self.os_places_client.nearest(latitude, longitude)
        if not records:
            raise AddressNotFoundError("We couldn't find an address there")
        return os_to_address(records[0])

    # NEW (#71) Rule 10: "NW1 8AH" -> every address on that postcode, to pick from
    def addresses_on_postcode(self, postcode: str) -> list[AddressOut]:
        cleaned = postcode.replace(" ", "").upper()
        if not POSTCODE_PATTERN.match(cleaned):            # same check as Rule 2
            raise PostcodeNotFoundError("Postcode not found")
        if self.os_places_client is None:
            raise AddressSearchDownError("Address search is switched off")
        records = self.os_places_client.addresses_for_postcode(cleaned)
        if not records:
            raise PostcodeNotFoundError("Postcode not found")
        return [os_to_address(record) for record in records]
