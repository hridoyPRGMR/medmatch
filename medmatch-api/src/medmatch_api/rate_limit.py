"""Request limit for the endpoints that spend Gemini quota.

Counts are kept in memory: enough for one API process, and reset on restart.
"""

import math
import time
from collections import deque

from fastapi import HTTPException, Request

HOUR = 3600.0
DAY = 86400.0


class RateLimiter:
    def __init__(self, clock=time.monotonic) -> None:
        self.clock = clock
        self.total: deque[float] = deque()
        self.visitors: dict[str, deque[float]] = {}

    def check(self, visitor: str, per_hour: int, per_day: int) -> float:
        """Record one request and return 0, or the seconds to wait. 0 = off."""
        now = self.clock()
        _drop_old(self.total, now - DAY)
        for key in list(self.visitors):
            _drop_old(self.visitors[key], now - HOUR)
            if not self.visitors[key]:
                del self.visitors[key]
        mine = self.visitors.get(visitor, deque())
        if per_day and len(self.total) >= per_day:
            return self.total[0] + DAY - now
        if per_hour and len(mine) >= per_hour:
            return mine[0] + HOUR - now
        self.total.append(now)
        self.visitors.setdefault(visitor, mine).append(now)
        return 0


def _drop_old(times: deque[float], cutoff: float) -> None:
    while times and times[0] <= cutoff:
        times.popleft()


limiter = RateLimiter()


def visitor_address(request: Request) -> str:
    # The reverse proxy puts the real client first. A direct caller can fake
    # this header, which is why there is also a limit across all visitors.
    forwarded = request.headers.get("x-forwarded-for", "").split(",")[0].strip()
    return forwarded or (request.client.host if request.client else "unknown")


def limit_ai_requests(request: Request) -> None:
    settings = request.app.state.settings
    wait = limiter.check(
        visitor_address(request),
        settings.rate_limit_per_hour,
        settings.rate_limit_per_day,
    )
    if wait:
        minutes = math.ceil(wait / 60)
        raise HTTPException(
            status_code=429,
            detail=f"Demo request limit reached. Try again in {minutes} min.",
            headers={"Retry-After": str(math.ceil(wait))},
        )
