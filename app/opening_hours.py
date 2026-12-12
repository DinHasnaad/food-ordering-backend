# opening_hours.py
# Works out if a restaurant is OPEN NOW from its opening_hours (the JSONB column),
# e.g. {"mon": "11:00-23:00", "fri": "17:00-02:00", ...}
# Always uses UK time, whatever time zone the server is in (AWS servers use UTC).

from datetime import datetime, time
from zoneinfo import ZoneInfo   # built into Python; on Windows it needs the "tzdata" package

UK = ZoneInfo("Europe/London")  # UK time, including summer time (BST)

# Python's weekday() gives 0 for Monday ... 6 for Sunday.
# This list turns that number into the key used in opening_hours.
DAY_KEYS = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]


# Turns "11:00-23:00" into two time objects: (11:00, 23:00)
def split_hours(hours: str) -> tuple[time, time]:
    start_text, end_text = hours.split("-")
    return time.fromisoformat(start_text), time.fromisoformat(end_text)


# Returns (is_open, label), e.g. (True, "Open until 23:00") or (False, "Closed, opens at 11:00")
# "now" is passed in so the tests can choose any day and time.
def open_status(opening_hours: dict, now: datetime) -> tuple[bool, str]:
    now_time = now.time()
    today = DAY_KEYS[now.weekday()]
    yesterday = DAY_KEYS[(now.weekday() - 1) % 7]   # % 7: Monday's "yesterday" is Sunday
    tomorrow = DAY_KEYS[(now.weekday() + 1) % 7]

    # Rule 1: still open from YESTERDAY's hours that run past midnight.
    # e.g. Friday 17:00-02:00, and now is Saturday 01:30 -> open until 02:00.
    # end < start means the closing time is after midnight.
    if yesterday in opening_hours:
        start, end = split_hours(opening_hours[yesterday])
        if end < start and now_time < end:
            return True, f"Open until {end:%H:%M}"

    # Rule 2: TODAY's hours
    if today in opening_hours:
        start, end = split_hours(opening_hours[today])
        if end < start:
            # Closes after midnight (e.g. 17:00-02:00): open from start until midnight
            if now_time >= start:
                return True, f"Open until {end:%H:%M}"
        elif start <= now_time < end:
            # Normal day (e.g. 11:00-23:00)
            return True, f"Open until {end:%H:%M}"
        # Not open yet today
        if now_time < start:
            return False, f"Closed, opens at {start:%H:%M}"

    # Rule 3: closed for the rest of today -> say when it opens tomorrow
    if tomorrow in opening_hours:
        start, _ = split_hours(opening_hours[tomorrow])   # _ = a value we don't need
        return False, f"Closed, opens tomorrow at {start:%H:%M}"
    return False, "Closed"


# The current UK date and time (used by the service when no time is given)
def uk_now() -> datetime:
    return datetime.now(UK)
