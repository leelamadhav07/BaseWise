"""OAuth 2.0 login scaffolding for Google and GitHub.

Uses stdlib urllib so zero extra dependencies are required. Provider buttons
gracefully disable when client credentials are not configured in the environment.
"""

import json
import os
import secrets
import threading
import time
from typing import Any, Optional
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request as UrlRequest, urlopen

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from fastapi.responses import RedirectResponse

from app.core.config import get_frontend_url
from app.dependencies.auth import get_auth_service, rate_limit_auth
from app.services.auth_service import AuthService, InactiveUserError


router = APIRouter(
    prefix="/auth/oauth",
    tags=["OAuth Authentication"],
)

_STATE_TTL_SECONDS = 600
_state_lock = threading.Lock()
_pending_states: dict[str, dict[str, Any]] = {}

SUPPORTED_PROVIDERS = ("google", "github")


def _oauth_redirect_base() -> str:
    return (os.getenv("OAUTH_REDIRECT_BASE_URL") or "http://localhost:8000").rstrip("/")


def _provider_config(provider: str) -> dict[str, str]:
    if provider == "google":
        return {
            "client_id": (os.getenv("GOOGLE_CLIENT_ID") or "").strip(),
            "client_secret": (os.getenv("GOOGLE_CLIENT_SECRET") or "").strip(),
            "auth_url": "https://accounts.google.com/o/oauth2/v2/auth",
            "token_url": "https://oauth2.googleapis.com/token",
            "scope": "openid email profile",
            "redirect_uri": f"{_oauth_redirect_base()}/auth/oauth/google/callback",
        }
    if provider == "github":
        return {
            "client_id": (os.getenv("GITHUB_CLIENT_ID") or "").strip(),
            "client_secret": (os.getenv("GITHUB_CLIENT_SECRET") or "").strip(),
            "auth_url": "https://github.com/login/oauth/authorize",
            "token_url": "https://github.com/login/oauth/access_token",
            "scope": "read:user user:email",
            "redirect_uri": f"{_oauth_redirect_base()}/auth/oauth/github/callback",
        }
    raise HTTPException(
        status_code=status.HTTP_400_BAD_REQUEST,
        detail=f"Unsupported OAuth provider '{provider}'. Supported: google, github.",
    )


def is_provider_configured(provider: str) -> bool:
    try:
        cfg = _provider_config(provider)
    except HTTPException:
        return False
    return bool(cfg["client_id"] and cfg["client_secret"])


def _issue_state(provider: str) -> str:
    now = time.monotonic()
    state = secrets.token_urlsafe(32)
    with _state_lock:
        expired = [k for k, v in _pending_states.items() if now > v["expires_at"]]
        for key in expired:
            _pending_states.pop(key, None)
        _pending_states[state] = {
            "provider": provider,
            "expires_at": now + _STATE_TTL_SECONDS,
        }
    return state


def _consume_state(state: str, provider: str) -> None:
    if not state or not state.strip():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Missing OAuth CSRF state parameter.",
        )
    now = time.monotonic()
    with _state_lock:
        entry = _pending_states.pop(state, None)
    if entry is None or now > entry["expires_at"] or entry["provider"] != provider:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid or expired OAuth state parameter.",
        )


def _http_json(
    url: str,
    *,
    method: str = "GET",
    data: Optional[bytes] = None,
    headers: Optional[dict[str, str]] = None,
) -> Any:
    req = UrlRequest(url, data=data, headers=headers or {}, method=method)
    try:
        with urlopen(req, timeout=10) as resp:
            raw = resp.read().decode("utf-8")
            return json.loads(raw)
    except (HTTPError, URLError, TimeoutError, ValueError) as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"OAuth provider request failed: {type(exc).__name__}.",
        ) from exc


def _exchange_code_for_profile(provider: str, code: str, cfg: dict[str, str]) -> tuple[str, str]:
    body = urlencode(
        {
            "client_id": cfg["client_id"],
            "client_secret": cfg["client_secret"],
            "code": code,
            "redirect_uri": cfg["redirect_uri"],
            **({"grant_type": "authorization_code"} if provider == "google" else {}),
        }
    ).encode("utf-8")

    token_data = _http_json(
        cfg["token_url"],
        method="POST",
        data=body,
        headers={
            "Content-Type": "application/x-www-form-urlencoded",
            "Accept": "application/json",
        },
    )
    access_token = token_data.get("access_token") if isinstance(token_data, dict) else None
    if not access_token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=f"Failed to obtain access token from {provider}.",
        )

    auth_headers = {
        "Authorization": f"Bearer {access_token}",
        "Accept": "application/json",
        "User-Agent": "BaseWise-OAuth",
    }
    if provider == "google":
        profile = _http_json(
            "https://www.googleapis.com/oauth2/v2/userinfo",
            headers=auth_headers,
        )
        return str(profile.get("email") or ""), str(profile.get("name") or "")

    profile = _http_json("https://api.github.com/user", headers=auth_headers)
    email = str(profile.get("email") or "")
    name = str(profile.get("name") or profile.get("login") or "")
    if not email:
        emails = _http_json("https://api.github.com/user/emails", headers=auth_headers)
        if isinstance(emails, list):
            primary = next(
                (item for item in emails if item.get("primary") and item.get("verified")),
                next((item for item in emails if item.get("verified")), None),
            )
            if primary:
                email = str(primary.get("email") or "")
    return email, name


def reset_oauth_states() -> None:
    """Clear stored CSRF states (for tests)."""
    with _state_lock:
        _pending_states.clear()


@router.get("/providers")
def list_oauth_providers():
    """Return configured status for OAuth providers without exposing secrets."""
    return {
        "google": is_provider_configured("google"),
        "github": is_provider_configured("github"),
        "supabase": bool(
            (os.getenv("SUPABASE_OAUTH_CLIENT_ID") or "").strip()
            and (os.getenv("SUPABASE_OAUTH_CLIENT_SECRET") or "").strip()
        ),
    }


@router.get("/{provider}/login", dependencies=[Depends(rate_limit_auth)])
def oauth_login(
    provider: str,
    redirect: bool = Query(default=False),
):
    provider_key = provider.strip().lower()
    cfg = _provider_config(provider_key)
    if not (cfg["client_id"] and cfg["client_secret"]):
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=(
                f"{provider_key.title()} OAuth is not configured. "
                f"Set {provider_key.upper()}_CLIENT_ID and {provider_key.upper()}_CLIENT_SECRET in .env."
            ),
        )

    state = _issue_state(provider_key)
    params = {
        "client_id": cfg["client_id"],
        "redirect_uri": cfg["redirect_uri"],
        "scope": cfg["scope"],
        "state": state,
        "response_type": "code",
    }
    if provider_key == "google":
        params["access_type"] = "offline"
        params["prompt"] = "select_account"

    auth_url = f"{cfg['auth_url']}?{urlencode(params)}"
    if redirect:
        return RedirectResponse(url=auth_url, status_code=status.HTTP_302_FOUND)
    return {"provider": provider_key, "authorization_url": auth_url, "state": state}


def _wants_json(request: Request, response_format: Optional[str]) -> bool:
    if (response_format or "").strip().lower() == "json":
        return True
    accept = request.headers.get("accept", "").lower()
    return "application/json" in accept and "text/html" not in accept


@router.get(
    "/{provider}/callback",
    dependencies=[Depends(rate_limit_auth)],
)
def oauth_callback(
    provider: str,
    request: Request,
    code: str = Query(default=""),
    state: str = Query(default=""),
    format: Optional[str] = Query(default=None),
    auth_service: AuthService = Depends(get_auth_service),
):
    provider_key = provider.strip().lower()
    cfg = _provider_config(provider_key)
    if not (cfg["client_id"] and cfg["client_secret"]):
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=f"{provider_key.title()} OAuth is not configured.",
        )

    _consume_state(state, provider_key)
    if not code or not code.strip():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Missing OAuth authorization code.",
        )

    email, full_name = _exchange_code_for_profile(provider_key, code.strip(), cfg)
    try:
        user = auth_service.upsert_oauth_user(
            email=email,
            full_name=full_name,
            provider=provider_key,
        )
        tokens = auth_service.issue_token_pair(user)
    except InactiveUserError as exc:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=str(exc),
        ) from exc
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc

    if _wants_json(request, format):
        return tokens

    fragment = urlencode(
        {
            "access_token": tokens["access_token"],
            "refresh_token": tokens["refresh_token"],
        }
    )
    redirect_url = f"{get_frontend_url()}/oauth/callback#{fragment}"
    return RedirectResponse(url=redirect_url, status_code=status.HTTP_302_FOUND)
