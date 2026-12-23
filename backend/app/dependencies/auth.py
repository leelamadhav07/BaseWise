from collections import defaultdict, deque
import hashlib
import math
import os
from pathlib import Path
import threading
import time
from typing import Optional

from fastapi import Depends, HTTPException, Request, status
from fastapi.security import OAuth2PasswordBearer

from app.core.app_state_db import get_app_database_url
from app.schemas.auth import UserResponse
from app.services.auth_service import (
    DEFAULT_AUTH_DB_PATH,
    AuthService,
    InvalidTokenError,
)


oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/auth/login")

_auth_lock = threading.Lock()
_default_auth_service: Optional[AuthService] = None
_default_auth_path: Optional[str] = None


def get_auth_service() -> AuthService:
    """Return a shared AuthService scoped to the configured app-state store."""
    global _default_auth_service, _default_auth_path
    app_url = get_app_database_url()
    if app_url:
        target_key = f"postgres:{hashlib.sha256(app_url.encode('utf-8')).hexdigest()}"
    else:
        target_key = str(
            Path(
                os.getenv("AUTH_DB_PATH")
                or os.getenv("HISTORY_DB_PATH")
                or DEFAULT_AUTH_DB_PATH
            )
        )
    with _auth_lock:
        if _default_auth_service is None or _default_auth_path != target_key:
            _default_auth_service = AuthService(
                db_path=None if app_url else Path(target_key)
            )
            _default_auth_path = target_key
        return _default_auth_service


class SlidingWindowRateLimiter:
    """Thread-safe in-memory sliding-window rate limiter keyed by client IP and path."""

    def __init__(self, max_requests: int = 10, window_seconds: int = 60):
        self.max_requests = max_requests
        self.window_seconds = window_seconds
        self._hits: dict[str, deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()

    def check(self, key: str) -> None:
        now = time.monotonic()
        cutoff = now - self.window_seconds
        with self._lock:
            bucket = self._hits[key]
            while bucket and bucket[0] <= cutoff:
                bucket.popleft()
            if len(bucket) >= self.max_requests:
                retry_after = max(1, math.ceil(self.window_seconds - (now - bucket[0])))
                raise HTTPException(
                    status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                    detail="Too many authentication requests. Please try again later.",
                    headers={"Retry-After": str(retry_after)},
                )
            bucket.append(now)

    def reset(self) -> None:
        with self._lock:
            self._hits.clear()


_auth_rate_limiter = SlidingWindowRateLimiter(max_requests=10, window_seconds=60)


def get_auth_rate_limiter() -> SlidingWindowRateLimiter:
    return _auth_rate_limiter


def rate_limit_auth(
    request: Request,
    limiter: SlidingWindowRateLimiter = Depends(get_auth_rate_limiter),
) -> None:
    client_host = request.client.host if request.client else "unknown"
    key = f"{client_host}:{request.url.path}"
    limiter.check(key)


def get_current_user(
    token: str = Depends(oauth2_scheme),
    auth_service: AuthService = Depends(get_auth_service),
) -> UserResponse:
    credentials_exc = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Could not validate credentials.",
        headers={"WWW-Authenticate": "Bearer"},
    )
    try:
        payload = auth_service.decode_access_token(token)
    except InvalidTokenError as exc:
        raise credentials_exc from exc

    user = auth_service.get_user_by_id(payload["user_id"])
    if user is None:
        raise credentials_exc

    return UserResponse.model_validate(user)


def get_current_active_user(
    current_user: UserResponse = Depends(get_current_user),
) -> UserResponse:
    if not current_user.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Inactive user account.",
        )
    return current_user
