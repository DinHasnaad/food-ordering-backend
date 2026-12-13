# login_limiter.py
# Blocks guessing passwords (#4): after 5 FAILED logins for the same email
# within 60 seconds, that email is blocked until the oldest failure is a minute old.
# A correct login clears the failures.
#
# Why not slowapi? slowapi counts EVERY request (good and bad). The story says
# "5 FAILED tries", so we count only the failures ourselves.
#
# The failures are kept in memory (a dictionary), so they are lost when the server
# restarts. That is fine for a short block. (With several servers on AWS we would
# keep them in Redis instead.)

import time


class LoginLimiter:
    def __init__(self, max_failures: int = 5, window_seconds: int = 60, clock=time.time):
        self.max_failures = max_failures       # 5 failed tries...
        self.window_seconds = window_seconds   # ...within 60 seconds
        self.clock = clock                     # time.time normally; a test passes a fake clock
        # email -> list of times (in seconds) of its recent failed logins
        self.failures: dict[str, list[float]] = {}

    # Private helper: only keep the failures from the last 60 seconds
    def _recent(self, email: str) -> list[float]:
        now = self.clock()
        recent = [t for t in self.failures.get(email, []) if now - t < self.window_seconds]
        self.failures[email] = recent
        return recent

    # Rule 1: is this email blocked right now? (5 or more failures in the last minute)
    def is_blocked(self, email: str) -> bool:
        return len(self._recent(email)) >= self.max_failures

    # Rule 2: remember one more failed login for this email
    def record_failure(self, email: str):
        self._recent(email).append(self.clock())

    # Rule 3: a correct login wipes the failures
    def record_success(self, email: str):
        self.failures.pop(email, None)   # pop with None = remove it if it is there, no error if not
