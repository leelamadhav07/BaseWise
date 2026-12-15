from collections import defaultdict, deque
from datetime import datetime, timezone
import math
import threading
import time
from typing import Callable, Optional

from fastapi import Depends, HTTPException, Request, status

from app.core.config import get_daily_query_limit_per_user, get_rate_limit_per_minute
from app.dependencies.auth import get_current_active_user
from app.schemas.auth import UserResponse


class SlidingWindowRateLimiter:
    """Thread-safe in-memory sliding-window rate limiter."""

    def __init__(
        self,
        max_requests: int = 30,
        window_seconds: int = 60,
        detail: str = "Too many requests. Please try again later.",
        limit_provider: Optional[Callable[[], int]] = None,
    ):
        self.max_requests = max_requests
        self.window_seconds = window_seconds
        self.detail = detail
        self._limit_provider = limit_provider
        self._hits: dict[str, deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()

    def check(self, key: str) -> None:
        limit = self._limit_provider() if self._limit_provider else self.max_requests
        now = time.monotonic()
        cutoff = now - self.window_seconds
        with self._lock:
            bucket = self._hits[key]
            while bucket and bucket[0] <= cutoff:
                bucket.popleft()
            if len(bucket) >= limit:
                retry_after = max(1, math.ceil(self.window_seconds - (now - bucket[0])))
                raise HTTPException(
                    status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                    detail=self.detail,
                    headers={"Retry-After": str(retry_after)},
                )
            bucket.append(now)

    def reset(self) -> None:
        with self._lock:
            self._hits.clear()


class DailyQueryQuotaLimiter:
    """Thread-safe per-user UTC daily LLM query spend cap."""

    def __init__(self, limit_provider: Callable[[], int] = get_daily_query_limit_per_user):
        self._limit_provider = limit_provider
        self._counts: dict[tuple[int, str], int] = {}
        self._lock = threading.Lock()

    def check_and_increment(self, user_id: int) -> None:
        limit = self._limit_provider()
        today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        key = (user_id, today)
        with self._lock:
            # Prune previous UTC dates opportunistically to keep memory bounded
            if len(self._counts) > 4096:
                stale_keys = [k for k in self._counts if k[1] != today]
                for stale in stale_keys:
                    self._counts.pop(stale, None)

            current = self._counts.get(key, 0)
            if current >= limit:
                raise HTTPException(
                    status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                    detail=f"Daily query limit of {limit} queries exceeded for your account. Try again tomorrow.",
                )
            self._counts[key] = current + 1

    def reset(self) -> None:
        with self._lock:
            self._counts.clear()


_user_rate_limiter = SlidingWindowRateLimiter(
    window_seconds=60,
    detail="Rate limit exceeded. Please wait before sending more requests.",
    limit_provider=get_rate_limit_per_minute,
)
_daily_query_quota = DailyQueryQuotaLimiter()


def get_user_rate_limiter() -> SlidingWindowRateLimiter:
    return _user_rate_limiter


def get_daily_query_quota() -> DailyQueryQuotaLimiter:
    return _daily_query_quota


def reset_all_limiters() -> None:
    _user_rate_limiter.reset()
    _daily_query_quota.reset()


def rate_limit_user_request(
    request: Request,
    current_user: UserResponse = Depends(get_current_active_user),
    limiter: SlidingWindowRateLimiter = Depends(get_user_rate_limiter),
) -> None:
    """Enforce per-user sliding-window rate limiting on expensive endpoints."""
    key = f"user:{current_user.id}:{request.url.path}"
    limiter.check(key)


def enforce_daily_llm_quota(
    current_user: UserResponse = Depends(get_current_active_user),
    quota: DailyQueryQuotaLimiter = Depends(get_daily_query_quota),
) -> None:
    """Enforce per-user daily LLM query cap to protect API spend."""
    quota.check_and_increment(current_user.id)
