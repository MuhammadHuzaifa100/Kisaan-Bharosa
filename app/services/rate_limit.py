"""In-process rate limiting for the endpoints that cost money or invite abuse.

Two things need a cap: every photograph analysis bills a vision model, and the complaint
register accepts anonymous filings. Both use a sliding window per key, held in memory.

This is per process. Two uvicorn workers get two independent budgets, so a deployment
that scales horizontally should move the store to Redis rather than assume the limits
are shared.
"""

import math
import threading
import time
from collections import deque

from app.config import settings


class RateLimiter:
    def __init__(self, limit_setting: str, window_setting: str) -> None:
        self._limit_setting = limit_setting
        self._window_setting = window_setting
        self._hits: dict[str, deque[float]] = {}
        # FastAPI runs sync endpoints on a thread pool, so two requests can reach the same
        # dictionary at once. Without this lock the expiry scan raised
        # "dictionary changed size during iteration" and dropped a live request.
        self._lock = threading.Lock()

    def check(self, key: str) -> int | None:
        """Record a request. Returns the seconds to wait when the caller is over budget.

        Settings are read per call so that a changed limit takes effect without a restart
        and so that tests can lower it.
        """
        limit = getattr(settings, self._limit_setting)
        window = getattr(settings, self._window_setting)
        now = time.monotonic()

        with self._lock:
            self._expire(now, window)
            hits = self._hits.get(key)
            if hits is None:
                hits = deque()
                self._hits[key] = hits

            if len(hits) >= limit:
                # At least a second: a Retry-After of 0 invites an immediate retry loop.
                return max(1, math.ceil(window - (now - hits[0])))

            hits.append(now)
            return None

    def _expire(self, now: float, window: float) -> None:
        """Forget keys whose whole window has passed.

        Without this the dictionary keeps one entry per address that ever sent a
        request, so an open endpoint leaks a little memory for every visitor. The
        scan is linear but the dictionary only holds keys seen in the last window,
        which is the number of active clients rather than the number ever seen.

        Called with the lock held.
        """
        stale = [key for key, hits in self._hits.items() if not hits or now - hits[-1] >= window]
        for key in stale:
            self._hits.pop(key, None)

    def reset(self) -> None:
        with self._lock:
            self._hits.clear()


analysis_limiter = RateLimiter("ANALYSIS_RATE_LIMIT_REQUESTS", "ANALYSIS_RATE_LIMIT_WINDOW_SECONDS")
complaint_limiter = RateLimiter(
    "COMPLAINT_RATE_LIMIT_REQUESTS", "COMPLAINT_RATE_LIMIT_WINDOW_SECONDS"
)
