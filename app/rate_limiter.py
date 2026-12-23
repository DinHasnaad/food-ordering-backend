# rate_limiter.py (#12)
# Limits how many times one KEY (e.g. one IP address) may do something in a time window.
# Used for sign up: at most 3 sign-up requests per minute from the same address,
# so a script can't create thousands of fake accounts.
#
# How it works ("sliding window"): for each key we keep the times of its recent
# requests. A new request is allowed only if fewer than max_requests happened in
# the last window_seconds. Older times are thrown away.
#
# Different from LoginLimiter (#4): that one counts only FAILED logins per email.
# This one counts EVERY request, good or bad, because even successful sign-ups
# in bulk are the attack here.
#
# Kept in memory, like LoginLimiter: lost on restart, and each server has its own
# count. (With several servers on AWS/EKS we would keep the counts in Redis.)

import time


class RateLimiter:
    def __init__(self, max_requests: int, window_seconds: int = 60, clock=time.time):
        self.max_requests = max_requests       # e.g. 3 requests...
        self.window_seconds = window_seconds   # ...per 60 seconds
        self.clock = clock                     # time.time normally; a test passes a fake clock
        # key (e.g. "203.0.113.5") -> list of times (in seconds) of its recent requests
        self.requests: dict[str, list[float]] = {}

    # Rule 1: only the requests from the last window count; older ones are forgotten
    # Rule 2: allowed if fewer than max_requests are left -> this request is counted too
    # Rule 3: not allowed -> NOT counted, so waiting is enough to get back in
    def allow(self, key: str) -> bool:
        now = self.clock()
        recent = [t for t in self.requests.get(key, []) if now - t < self.window_seconds]
        if len(recent) >= self.max_requests:
            self.requests[key] = recent
            return False
        recent.append(now)
        self.requests[key] = recent
        return True

    # Forget every count (used by tests so one test can't affect the next)
    def reset(self):
        self.requests.clear()
