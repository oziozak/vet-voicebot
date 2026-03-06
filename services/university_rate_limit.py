import math
import threading
import time
from collections import defaultdict, deque

from fastapi import HTTPException, status


class _FixedWindowPerUserLimiter:
    def __init__(self) -> None:
        self._buckets: dict[str, deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()

    def check(self, key: str, *, limit: int, window_seconds: int) -> int | None:
        now = time.time()
        window_start = now - window_seconds

        with self._lock:
            bucket = self._buckets[key]
            while bucket and bucket[0] <= window_start:
                bucket.popleft()

            if len(bucket) >= limit:
                retry_after = max(1, math.ceil((bucket[0] + window_seconds) - now))
                return retry_after

            bucket.append(now)
            return None

    def reset(self) -> None:
        with self._lock:
            self._buckets.clear()


_limiter = _FixedWindowPerUserLimiter()


def enforce_university_rate_limit(
    *,
    action: str,
    user_key: str,
    limit: int,
    window_seconds: int = 60,
) -> None:
    retry_after = _limiter.check(
        f"{action}:{user_key}",
        limit=limit,
        window_seconds=window_seconds,
    )
    if retry_after is None:
        return

    raise HTTPException(
        status_code=status.HTTP_429_TOO_MANY_REQUESTS,
        detail=f"Too many {action} requests. Please try again later.",
        headers={"Retry-After": str(retry_after)},
    )


def _reset_university_rate_limiter_for_tests() -> None:
    _limiter.reset()
