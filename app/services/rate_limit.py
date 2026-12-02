"""In-process rate limiting for the endpoints that cost money or invite abuse.

Two things need a cap: every photograph analysis bills a vision model, and the complaint
register accepts anonymous filings. Both use a sliding window per key, held in memory.

This is per process. Two uvicorn workers get two independent budgets, so a deployment
that scales horizontally should move the store to Redis rather than assume the limits
are shared.
"""

import math
import time
from collections import deque

from app.config import settings


class RateLimiter:
    def __init__(self, limit_setting: str, window_setting: str) -> None:
        self._limit_setting = limit_setting
        self._window_setting = window_setting
        self._hits: dict[str, deque[float]] = {}

    def check(self, key: str) -> int | None:
        """Record a request. Returns the seconds to wait when the caller is over budget.

        Settings are read per call so that a changed limit takes effect without a restart
        and so that tests can lower it.
        """
        limit = getattr(settings, self._limit_setting)
        window = getattr(settings, self._window_setting)
        now = time.monotonic()

        hits = self._hits.setdefault(key, deque())
        while hits and now - hits[0] >= window:
            hits.popleft()

        if len(hits) >= limit:
            # At least a second: a Retry-After of 0 invites an immediate retry loop.
            return max(1, math.ceil(window - (now - hits[0])))

        hits.append(now)
        return None

    def reset(self) -> None:
        self._hits.clear()


analysis_limiter = RateLimiter(
    "ANALYSIS_RATE_LIMIT_REQUESTS", "ANALYSIS_RATE_LIMIT_WINDOW_SECONDS"
)
complaint_limiter = RateLimiter(
    "COMPLAINT_RATE_LIMIT_REQUESTS", "COMPLAINT_RATE_LIMIT_WINDOW_SECONDS"
)
