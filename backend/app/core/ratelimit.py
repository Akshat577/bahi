"""Simple in-memory rate limits (per process). Enough for one server; use Redis when running several."""

import threading
import time
from collections import defaultdict, deque

from app.core.config import settings
from app.core.errors import TooManyRequests


class RateLimit:
    def __init__(self, limit: int, window_seconds: int, what: str):
        self.limit, self.window, self.what = limit, window_seconds, what
        self._hits: dict[str, deque] = defaultdict(deque)
        self._lock = threading.Lock()

    def _trim(self, key: str, now: float) -> deque:
        hits = self._hits[key]
        while hits and hits[0] <= now - self.window:
            hits.popleft()
        return hits

    def check(self, key: str) -> None:
        """Refuse if `key` is already at its limit, without counting this attempt."""
        if not settings.rate_limits_on:
            return
        with self._lock:
            hits = self._trim(key, time.monotonic())
            if len(hits) >= self.limit:
                wait = max(1, int((hits[0] + self.window - time.monotonic()) / 60) + 1)
                raise TooManyRequests(f"Too many {self.what}. Try again in {wait} minute{'s' if wait > 1 else ''}.")

    def hit(self, key: str) -> None:
        """Count an attempt, refusing it if over the limit."""
        if not settings.rate_limits_on:
            return
        self.check(key)
        with self._lock:
            self._hits[key].append(time.monotonic())

    def reset_key(self, key: str) -> None:
        with self._lock:
            self._hits.pop(key, None)

    def reset(self) -> None:
        with self._lock:
            self._hits.clear()


FAILED_LOGIN = RateLimit(10, 15 * 60, "failed login attempts")  # per email and per IP
REGISTER = RateLimit(10, 60 * 60, "sign-ups from this network")  # per IP
GSTIN_LOOKUP = RateLimit(60, 60 * 60, "GSTIN lookups")  # per business: they spend paid credits
FORGOT_PASSWORD = RateLimit(5, 60 * 60, "password reset requests")  # per email and per IP
VERIFY_RESEND = RateLimit(5, 60 * 60, "verification emails")  # per user
BILL_SCAN = RateLimit(60, 60 * 60, "bill scans")  # per business: AI reads cost money
STATEMENT_IMPORT = RateLimit(30, 60 * 60, "statement imports")  # per business: AI reads cost money
