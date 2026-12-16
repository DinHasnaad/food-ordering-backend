# test_delivery_time.py
# Tests the countdown maths in delivery_time.py (#54). No database needed.

from app.delivery_time import delivery_minutes, travel_minutes


# Travel: 4 minutes a mile, but at least 5 minutes; unknown distance = 10 minutes
def test_travel_minutes():
    assert travel_minutes(0.5) == 5        # 2 min -> the minimum of 5
    assert travel_minutes(2) == 8          # 2 miles x 4
    assert travel_minutes(None) == 10      # postcode not found


# Total = LONGEST prep (dishes cook at the same time) + 5 pickup + travel
def test_delivery_minutes_uses_longest_prep():
    assert delivery_minutes([7, 12, 3], 2) == 12 + 5 + 8
