# test_opening_hours.py
# Tests the open_status RULES with fixed days and times (no database needed).
# 14 Dec 2026 is a Monday, 18 Dec a Friday, 19 Dec a Saturday.

from datetime import datetime

from app.opening_hours import UK, open_status

DAY_HOURS = {"mon": "11:00-23:00", "fri": "11:00-23:00", "sat": "11:00-23:00"}
LATE_HOURS = {"fri": "17:00-02:00", "sat": "17:00-02:00"}


# Rule 2: inside today's hours -> open
def test_open_during_the_day():
    now = datetime(2026, 12, 14, 13, 0, tzinfo=UK)          # Monday 13:00
    assert open_status(DAY_HOURS, now) == (True, "Open until 23:00")


# Rule 2: before opening -> closed, with the opening time
def test_closed_before_opening():
    now = datetime(2026, 12, 14, 9, 30, tzinfo=UK)          # Monday 09:30
    assert open_status(DAY_HOURS, now) == (False, "Closed, opens at 11:00")


# Rule 1: closes after midnight -> still open at 01:30 the next day
def test_open_after_midnight():
    now = datetime(2026, 12, 19, 1, 30, tzinfo=UK)          # Saturday 01:30 (Friday's hours)
    assert open_status(LATE_HOURS, now) == (True, "Open until 02:00")


# Rule 3: after closing -> closed, opens tomorrow
def test_closed_after_closing():
    now = datetime(2026, 12, 18, 23, 30, tzinfo=UK)         # Friday 23:30
    assert open_status(DAY_HOURS, now) == (False, "Closed, opens tomorrow at 11:00")
