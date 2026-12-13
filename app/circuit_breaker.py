# circuit_breaker.py
# A CIRCUIT BREAKER protects our app from a slow or broken outside service
# (here: postcodes.io). Same idea as the 16-11 ticket:
#   CLOSED    = normal, every call goes through
#   OPEN      = too many failures in a row, calls are blocked straight away
#               (we don't wait for a service we know is down)
#   HALF_OPEN = after recovery_timeout seconds, ONE trial call is let through:
#               success -> CLOSED again, failure -> OPEN again

import time


class CircuitBreaker:
    def __init__(self, failure_threshold: int = 3, recovery_timeout: int = 30):
        self.failure_threshold = failure_threshold   # failures in a row before we OPEN
        self.recovery_timeout = recovery_timeout     # seconds to wait before a trial call
        self.state = "CLOSED"
        self.failure_count = 0
        self.opened_at = None                        # time.time() when it last opened

    # Ask BEFORE calling the outside service: True = go ahead, False = blocked
    def allow_request(self) -> bool:
        if self.state == "OPEN":
            seconds_open = time.time() - self.opened_at
            if seconds_open >= self.recovery_timeout:
                self.state = "HALF_OPEN"   # time is up: allow ONE trial call
                return True
            return False                   # still OPEN: block
        if self.state == "HALF_OPEN":
            return False                   # a trial call is already running: block the rest (Pawan's fix)
        return True                        # CLOSED: normal

    # Call AFTER the outside service answered properly
    def record_success(self):
        self.state = "CLOSED"
        self.failure_count = 0
        self.opened_at = None

    # Call AFTER the outside service failed (timeout, error 500, no connection)
    def record_failure(self):
        if self.state == "HALF_OPEN":
            self.open_circuit()            # the trial call failed: OPEN again
            return
        self.failure_count = self.failure_count + 1
        if self.failure_count >= self.failure_threshold:
            self.open_circuit()

    def open_circuit(self):
        self.state = "OPEN"
        self.opened_at = time.time()
