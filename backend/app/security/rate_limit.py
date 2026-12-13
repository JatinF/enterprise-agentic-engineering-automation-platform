"""In-process sliding-window rate limiter per client key."""

from __future__ import annotations

import threading
import time
from collections import defaultdict, deque
from typing import Deque, Dict, Optional, Tuple

from ..config import settings


class SlidingWindowRateLimiter:
    """Thread-safe 60-second sliding-window rate limiter."""

    def __init__(self, limit_per_minute: Optional[int] = None, window_seconds: float = 60.0) -> None:
        self.limit_per_minute = settings.rate_limit_per_minute if limit_per_minute is None else limit_per_minute
        self.window_seconds = window_seconds
        self._buckets: Dict[str, Deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()

    def check(self, key: str) -> Tuple[bool, int, float]:
        """Return (allowed, remaining, retry_after_seconds)."""
        if self.limit_per_minute <= 0:
            return True, 0, 0.0
        now = time.monotonic()
        cutoff = now - self.window_seconds
        with self._lock:
            bucket = self._buckets[key]
            while bucket and bucket[0] <= cutoff:
                bucket.popleft()
            if len(bucket) >= self.limit_per_minute:
                retry_after = max(0.1, round(bucket[0] + self.window_seconds - now, 2))
                return False, 0, retry_after
            bucket.append(now)
            remaining = max(0, self.limit_per_minute - len(bucket))
            return True, remaining, 0.0

    def reset(self) -> None:
        with self._lock:
            self._buckets.clear()


_RATE_LIMITER: Optional[SlidingWindowRateLimiter] = None


def get_rate_limiter() -> SlidingWindowRateLimiter:
    global _RATE_LIMITER
    if _RATE_LIMITER is None:
        _RATE_LIMITER = SlidingWindowRateLimiter()
    return _RATE_LIMITER


def reset_rate_limiter() -> None:
    global _RATE_LIMITER
    _RATE_LIMITER = None
