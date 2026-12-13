# distance.py
# Works out the distance in MILES between two points on a map (latitude, longitude),
# using the HAVERSINE formula: the straight-line distance over the curved Earth.
# Used for #17: "only restaurants that deliver to me, nearest first".

from math import asin, cos, radians, sin, sqrt

EARTH_RADIUS_MILES = 3958.8


def miles_between(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    # The formula works in radians, not degrees
    lat1, lng1, lat2, lng2 = map(radians, [lat1, lng1, lat2, lng2])
    a = sin((lat2 - lat1) / 2) ** 2 + cos(lat1) * cos(lat2) * sin((lng2 - lng1) / 2) ** 2
    return 2 * EARTH_RADIUS_MILES * asin(sqrt(a))
