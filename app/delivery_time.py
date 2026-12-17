# delivery_time.py (#54)
# Works out how long an order will take to arrive, for the live countdown.
# A plain function with no database, so it is easy to test.

PICKUP_MINUTES = 5          # the rider collects the food from the restaurant
MINUTES_PER_MILE = 4        # rough London riding speed
MIN_TRAVEL_MINUTES = 5      # even a very short trip takes about 5 minutes
UNKNOWN_TRAVEL_MINUTES = 10 # used when we can't find the delivery postcode
QUICK_MINUTES = 20          # SnackTrack's promise: food in about 20 minutes (#72)
# NEW (#54): extra minutes added to the time we PROMISE the customer, so the food usually
# arrives a little EARLY (customers are happier 2 minutes early than 2 minutes late)
BUFFER_MINUTES = 2


# Travel time for a distance in miles, e.g. 0.5 miles -> 5 min, 2 miles -> 8 min.
# miles=None means "distance unknown" (postcode lookup failed).
def travel_minutes(miles: float | None) -> int:
    if miles is None:
        return UNKNOWN_TRAVEL_MINUTES
    return max(MIN_TRAVEL_MINUTES, round(miles * MINUTES_PER_MILE))


# Total minutes from payment to the door:
# longest prep time of any dish + rider pickup + travel.
# (The kitchen cooks the dishes at the same time, so we take the LONGEST, not the sum.)
def delivery_minutes(prep_minutes: list[int], miles: float | None) -> int:
    return max(prep_minutes) + PICKUP_MINUTES + travel_minutes(miles)
