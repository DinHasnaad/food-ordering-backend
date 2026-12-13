# test_login_limiter.py
# Tests the LoginLimiter RULES (#4) with a FAKE clock, so no test has to wait a real minute.

from app.login_limiter import LoginLimiter

# A pretend clock: we choose what time it is by changing "now"
class FakeClock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):        # __call__ lets the limiter call it like time.time()
        return self.now

# Rule 1 + 2: 4 failures are allowed, the 5th failure blocks the email
def test_blocked_after_5_failures():
    limiter = LoginLimiter(clock=FakeClock())
    for _ in range(4):
        limiter.record_failure("sam@example.com")
    assert limiter.is_blocked("sam@example.com") is False
    limiter.record_failure("sam@example.com")
    assert limiter.is_blocked("sam@example.com") is True

# Rule 1: after a minute the old failures no longer count, so the block ends
def test_block_ends_after_a_minute():
    clock = FakeClock()
    limiter = LoginLimiter(clock=clock)
    for _ in range(5):
        limiter.record_failure("sam@example.com")
    clock.now = clock.now + 61          # 61 seconds later
    assert limiter.is_blocked("sam@example.com") is False

# Rule 3: a correct login clears the failures
def test_success_clears_failures():
    limiter = LoginLimiter(clock=FakeClock())
    for _ in range(4):
        limiter.record_failure("sam@example.com")
    limiter.record_success("sam@example.com")
    limiter.record_failure("sam@example.com")
    assert limiter.is_blocked("sam@example.com") is False   # only 1 failure now

# One email being blocked does not block anybody else
def test_other_emails_not_blocked():
    limiter = LoginLimiter(clock=FakeClock())
    for _ in range(5):
        limiter.record_failure("sam@example.com")
    assert limiter.is_blocked("amy@example.com") is False
