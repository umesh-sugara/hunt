import os
import time

os.environ.setdefault("MONGODB_URI", "mongodb://localhost:27017")
os.environ.setdefault("AUTH_SECRET", "test-secret-please-change-32bytes")

from hunt.auth.rate_limit import RateLimiter


def test_rate_limiter_allows_under_limit():
    limiter = RateLimiter(max_attempts=5, window_seconds=300)
    for _ in range(5):
        assert limiter.check("ip:1.2.3.4") is True


def test_rate_limiter_blocks_over_limit():
    limiter = RateLimiter(max_attempts=5, window_seconds=300)
    for _ in range(5):
        limiter.check("ip:1.2.3.4")
    assert limiter.check("ip:1.2.3.4") is False


def test_rate_limiter_window_resets_after_expiry():
    limiter = RateLimiter(max_attempts=2, window_seconds=1)
    assert limiter.check("ip:1.2.3.4") is True
    assert limiter.check("ip:1.2.3.4") is True
    assert limiter.check("ip:1.2.3.4") is False
    time.sleep(1.1)
    assert limiter.check("ip:1.2.3.4") is True


def test_rate_limiter_isolates_keys():
    limiter = RateLimiter(max_attempts=1, window_seconds=300)
    assert limiter.check("ip:1.1.1.1") is True
    assert limiter.check("ip:2.2.2.2") is True
    assert limiter.check("ip:1.1.1.1") is False
    assert limiter.check("ip:2.2.2.2") is False
