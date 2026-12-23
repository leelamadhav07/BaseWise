"""Supabase Management API OAuth 2.0 integration with PKCE (S256) and token refresh.

Allows authenticated users to authorize Supabase via OAuth 2.0 + PKCE, list their
projects, and connect passwordlessly through the Supabase Management API without
ever requesting or storing a plaintext PostgreSQL password.
"""

import base64
import hashlib
import json
import logging
import os
import re
import secrets
import threading
import time
from typing import Any, Optional
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request as UrlRequest, urlopen

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from fastapi.responses import RedirectResponse

from app.core.config import get_frontend_url, sanitize_log_message
from app.dependencies.auth import get_current_active_user
from app.dependencies.database import database_manager
from app.schemas.auth import UserResponse
from app.services.schema_service import SchemaService
from app.services.supabase_db_adapter import SupabaseManagementDatabase


logger = logging.getLogger(__name__)

router = APIRouter(
    prefix="/integrations/supabase",
    tags=["Supabase Integration"],
)

_STATE_TTL_SECONDS = 600
_TOKEN_EXPIRY_BUFFER_SECONDS = 60
_PROJECT_REF_RE = re.compile(r"^[a-z0-9]{6,40}$")
_USER_AGENT = "BaseWise-OAuth/1.0"
_lock = threading.Lock()
_pending_states: dict[str, dict[str, Any]] = {}
# Server-side only: {user_id: {"access_token": str, "refresh_token": str|None, "expires_at": float|None}}
_user_tokens: dict[int, dict[str, Any]] = {}


def _supabase_oauth_config() -> dict[str, str]:
    redirect_base = (os.getenv("OAUTH_REDIRECT_BASE_URL") or "http://localhost:8000").rstrip("/")
    return {
        "client_id": (os.getenv("SUPABASE_OAUTH_CLIENT_ID") or "").strip(),
        "client_secret": (os.getenv("SUPABASE_OAUTH_CLIENT_SECRET") or "").strip(),
        "auth_url": "https://api.supabase.com/v1/oauth/authorize",
        "token_url": "https://api.supabase.com/v1/oauth/token",
        "projects_url": "https://api.supabase.com/v1/projects",
        "redirect_uri": f"{redirect_base}/integrations/supabase/callback",
    }


def _require_configured(cfg: dict[str, str]) -> None:
    if not (cfg["client_id"] and cfg["client_secret"]):
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Supabase OAuth is not configured on the server.",
        )


def _generate_pkce_pair() -> tuple[str, str]:
    code_verifier = base64.urlsafe_b64encode(os.urandom(32)).rstrip(b"=").decode("ascii")
    digest = hashlib.sha256(code_verifier.encode("ascii")).digest()
    code_challenge = base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")
    return code_verifier, code_challenge


def _basic_auth_header(client_id: str, client_secret: str) -> str:
    raw = f"{client_id}:{client_secret}".encode("utf-8")
    return f"Basic {base64.b64encode(raw).decode('ascii')}"


def _wants_json(request: Request, response_format: Optional[str]) -> bool:
    if (response_format or "").strip().lower() == "json":
        return True
    accept = request.headers.get("accept", "").lower()
    return "application/json" in accept and "text/html" not in accept


def _extract_http_error_detail(exc: Exception) -> str:
    if isinstance(exc, HTTPError):
        body_text = ""
        try:
            raw_body = exc.read().decode("utf-8", errors="replace").strip()
            if raw_body:
                parsed = json.loads(raw_body)
                if isinstance(parsed, dict):
                    body_text = str(
                        parsed.get("message")
                        or parsed.get("error_description")
                        or parsed.get("error")
                        or ""
                    ).strip()
        except Exception:
            body_text = ""
        safe_body = sanitize_log_message(body_text)[:180]
        return f"HTTP {exc.code}" + (f": {safe_body}" if safe_body else "")
    return type(exc).__name__


def _store_token_payload(user_id: int, token_data: dict[str, Any]) -> None:
    access_token = str(token_data.get("access_token") or "")
    if not access_token:
        return
    refresh_token = token_data.get("refresh_token")
    expires_in = token_data.get("expires_in")
    expires_at: Optional[float] = None
    if isinstance(expires_in, (int, float)) and expires_in > 0:
        expires_at = time.time() + float(expires_in)
    with _lock:
        previous = _user_tokens.get(user_id) or {}
        _user_tokens[user_id] = {
            "access_token": access_token,
            "refresh_token": str(refresh_token) if refresh_token else previous.get("refresh_token"),
            "expires_at": expires_at,
        }


def _refresh_user_token(user_id: int) -> Optional[str]:
    """Refresh a user's Supabase OAuth access token using the stored refresh token."""
    cfg = _supabase_oauth_config()
    if not (cfg["client_id"] and cfg["client_secret"]):
        return None
    with _lock:
        entry = _user_tokens.get(user_id)
        refresh_token = entry.get("refresh_token") if entry else None
    if not refresh_token:
        return None

    req = UrlRequest(
        cfg["token_url"],
        data=urlencode(
            {
                "grant_type": "refresh_token",
                "refresh_token": str(refresh_token),
            }
        ).encode("utf-8"),
        headers={
            "Authorization": _basic_auth_header(cfg["client_id"], cfg["client_secret"]),
            "Content-Type": "application/x-www-form-urlencoded",
            "Accept": "application/json",
            "User-Agent": _USER_AGENT,
        },
        method="POST",
    )
    try:
        with urlopen(req, timeout=15) as resp:
            token_data = json.loads(resp.read().decode("utf-8"))
        if isinstance(token_data, dict) and token_data.get("access_token"):
            _store_token_payload(user_id, token_data)
            return str(token_data["access_token"])
    except (HTTPError, URLError, TimeoutError, ValueError) as exc:
        logger.warning(
            "Supabase token refresh failed for user %s: %s",
            user_id,
            _extract_http_error_detail(exc),
        )
    with _lock:
        _user_tokens.pop(user_id, None)
    return None


def _get_valid_access_token(user_id: int) -> Optional[str]:
    with _lock:
        entry = _user_tokens.get(user_id)
    if not entry:
        return None
    expires_at = entry.get("expires_at")
    if isinstance(expires_at, (int, float)) and time.time() >= (
        expires_at - _TOKEN_EXPIRY_BUFFER_SECONDS
    ):
        return _refresh_user_token(user_id)
    token = entry.get("access_token")
    return str(token) if token else None


def reset_supabase_oauth_state() -> None:
    """Clear in-memory OAuth state/tokens (for tests)."""
    with _lock:
        _pending_states.clear()
        _user_tokens.clear()


@router.get("/status")
def supabase_status(
    current_user: UserResponse = Depends(get_current_active_user),
):
    """Return whether the current user has an active Supabase OAuth session."""
    cfg = _supabase_oauth_config()
    configured = bool(cfg["client_id"] and cfg["client_secret"])
    connected = bool(_get_valid_access_token(current_user.id)) if configured else False
    return {
        "configured": configured,
        "connected": connected,
    }


@router.post("/disconnect")
def supabase_disconnect(
    current_user: UserResponse = Depends(get_current_active_user),
):
    """Clear the current user's stored Supabase OAuth tokens and active OAuth DB handle."""
    with _lock:
        _user_tokens.pop(current_user.id, None)
    if database_manager.is_connected(current_user.id):
        try:
            active_db = database_manager.get_database(current_user.id)
            if getattr(active_db, "connection_mode", None) == "oauth":
                database_manager.disconnect(current_user.id)
        except Exception:
            pass
    return {"connected": False, "provider": "supabase"}


@router.get("/connect")
def supabase_connect(
    current_user: UserResponse = Depends(get_current_active_user),
):
    """Return a Supabase Management API OAuth authorization URL with PKCE (S256)."""
    cfg = _supabase_oauth_config()
    _require_configured(cfg)

    now = time.monotonic()
    state = secrets.token_urlsafe(32)
    code_verifier, code_challenge = _generate_pkce_pair()
    with _lock:
        expired = [k for k, v in _pending_states.items() if now > v["expires_at"]]
        for key in expired:
            _pending_states.pop(key, None)
        _pending_states[state] = {
            "user_id": current_user.id,
            "code_verifier": code_verifier,
            "expires_at": now + _STATE_TTL_SECONDS,
        }

    params = {
        "client_id": cfg["client_id"],
        "redirect_uri": cfg["redirect_uri"],
        "response_type": "code",
        "state": state,
        "code_challenge": code_challenge,
        "code_challenge_method": "S256",
    }
    configured_scopes = (os.getenv("SUPABASE_OAUTH_SCOPES") or "").strip()
    if configured_scopes:
        params["scope"] = configured_scopes

    return {
        "provider": "supabase",
        "authorization_url": f"{cfg['auth_url']}?{urlencode(params)}",
        "state": state,
    }


@router.get("/callback")
def supabase_callback(
    request: Request,
    code: str = Query(default=""),
    state: str = Query(default=""),
    error: str = Query(default=""),
    error_description: str = Query(default=""),
    format: Optional[str] = Query(default=None),
):
    """Exchange Supabase OAuth authorization code using HTTP Basic Auth + PKCE verifier."""
    cfg = _supabase_oauth_config()
    _require_configured(cfg)
    wants_json = _wants_json(request, format)

    def _fail(status_code: int, message: str):
        if wants_json:
            raise HTTPException(status_code=status_code, detail=message)
        query = urlencode({"supabase": "error", "reason": sanitize_log_message(message)[:180]})
        return RedirectResponse(
            url=f"{get_frontend_url()}/workspace?{query}",
            status_code=status.HTTP_302_FOUND,
        )

    if error:
        msg = (error_description or error).strip()
        logger.warning("Supabase OAuth returned error: %s", sanitize_log_message(msg))
        return _fail(status.HTTP_400_BAD_REQUEST, f"Supabase authorization denied: {msg}")

    if not state or not state.strip():
        return _fail(status.HTTP_400_BAD_REQUEST, "Missing Supabase OAuth state parameter.")

    now = time.monotonic()
    with _lock:
        entry = _pending_states.pop(state, None)
    if entry is None or now > entry["expires_at"]:
        return _fail(
            status.HTTP_400_BAD_REQUEST,
            "OAuth session expired. Click Connect Supabase to try again.",
        )

    if not code or not code.strip():
        return _fail(status.HTTP_400_BAD_REQUEST, "Missing Supabase OAuth authorization code.")

    form_fields: dict[str, str] = {
        "grant_type": "authorization_code",
        "code": code.strip(),
        "redirect_uri": cfg["redirect_uri"],
    }
    code_verifier = entry.get("code_verifier")
    if code_verifier:
        form_fields["code_verifier"] = str(code_verifier)

    req = UrlRequest(
        cfg["token_url"],
        data=urlencode(form_fields).encode("utf-8"),
        headers={
            "Authorization": _basic_auth_header(cfg["client_id"], cfg["client_secret"]),
            "Content-Type": "application/x-www-form-urlencoded",
            "Accept": "application/json",
            "User-Agent": _USER_AGENT,
        },
        method="POST",
    )
    try:
        with urlopen(req, timeout=15) as resp:
            token_data = json.loads(resp.read().decode("utf-8"))
    except (HTTPError, URLError, TimeoutError, ValueError) as exc:
        detail = _extract_http_error_detail(exc)
        logger.warning("Supabase token exchange failed: %s", detail)
        return _fail(status.HTTP_502_BAD_GATEWAY, f"Supabase token exchange failed ({detail}).")

    if not isinstance(token_data, dict) or not token_data.get("access_token"):
        return _fail(status.HTTP_401_UNAUTHORIZED, "Supabase did not return an access token.")

    _store_token_payload(int(entry["user_id"]), token_data)

    if wants_json:
        return {"connected": True, "provider": "supabase"}

    return RedirectResponse(
        url=f"{get_frontend_url()}/workspace?supabase=connected",
        status_code=status.HTTP_302_FOUND,
    )


def _fetch_supabase_projects(user_id: int) -> list[dict[str, Any]]:
    cfg = _supabase_oauth_config()
    access_token = _get_valid_access_token(user_id)
    if not access_token:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Supabase account is not connected. Click Connect Supabase first.",
        )

    refreshed_once = False
    while True:
        req = UrlRequest(
            cfg["projects_url"],
            headers={
                "Authorization": f"Bearer {access_token}",
                "Accept": "application/json",
                "User-Agent": _USER_AGENT,
            },
            method="GET",
        )
        try:
            with urlopen(req, timeout=15) as resp:
                raw_projects = json.loads(resp.read().decode("utf-8"))
            break
        except HTTPError as exc:
            if exc.code == 401 and not refreshed_once:
                refreshed_once = True
                new_token = _refresh_user_token(user_id)
                if new_token:
                    access_token = new_token
                    continue
                raise HTTPException(
                    status_code=status.HTTP_401_UNAUTHORIZED,
                    detail="Supabase session expired. Please reconnect Supabase.",
                ) from exc
            detail = _extract_http_error_detail(exc)
            hint = ""
            if exc.code == 403 and "scope" in detail.lower():
                hint = (
                    " Enable 'projects:read' and 'database:read' under Supabase Organization Settings "
                    "→ OAuth Apps, then reconnect."
                )
            logger.warning("Failed to list Supabase projects: %s", detail)
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail=f"Failed to list Supabase projects ({detail}).{hint}",
            ) from exc
        except (URLError, TimeoutError, ValueError) as exc:
            detail = _extract_http_error_detail(exc)
            logger.warning("Failed to list Supabase projects: %s", detail)
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail=f"Failed to list Supabase projects ({detail}).",
            ) from exc

    projects: list[dict[str, Any]] = []
    if isinstance(raw_projects, list):
        for item in raw_projects:
            if isinstance(item, dict):
                projects.append(
                    {
                        "id": item.get("id"),
                        "name": item.get("name"),
                        "region": item.get("region"),
                        "status": item.get("status"),
                    }
                )
    return projects


@router.get("/projects")
def list_supabase_projects(
    current_user: UserResponse = Depends(get_current_active_user),
):
    """List Supabase projects for the authenticated user after OAuth connection."""
    cfg = _supabase_oauth_config()
    _require_configured(cfg)
    return {"projects": _fetch_supabase_projects(current_user.id)}


@router.post("/projects/{project_ref}/connect")
def connect_supabase_project(
    project_ref: str,
    name: Optional[str] = Query(default=None),
    current_user: UserResponse = Depends(get_current_active_user),
):
    """Connect directly to a Supabase project via OAuth Management API (no DB password)."""
    clean_ref = (project_ref or "").strip().lower()
    if not _PROJECT_REF_RE.match(clean_ref):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid Supabase project reference.",
        )

    cfg = _supabase_oauth_config()
    _require_configured(cfg)

    if not _get_valid_access_token(current_user.id):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Supabase account is not connected. Click Connect Supabase first.",
        )

    project_name = (name or "").strip() or clean_ref
    try:
        projects = _fetch_supabase_projects(current_user.id)
        match = next(
            (p for p in projects if str(p.get("id") or "").lower() == clean_ref),
            None,
        )
        if match is not None:
            project_name = str(match.get("name") or project_name).strip()
            proj_status = str(match.get("status") or "").strip().upper()
            if proj_status and proj_status != "ACTIVE_HEALTHY":
                if "INACTIVE" in proj_status or "PAUS" in proj_status:
                    raise HTTPException(
                        status_code=status.HTTP_400_BAD_REQUEST,
                        detail=(
                            f"Project \"{project_name}\" is paused in Supabase. "
                            "Restore it in your Supabase Dashboard before connecting."
                        ),
                    )
                if "COMING_UP" in proj_status or "RESTART" in proj_status or "RESTOR" in proj_status:
                    raise HTTPException(
                        status_code=status.HTTP_400_BAD_REQUEST,
                        detail=(
                            f"Project \"{project_name}\" is currently starting up ({proj_status}). "
                            "Wait a moment and try again."
                        ),
                    )
    except HTTPException:
        raise
    except Exception:
        # Don't block connection if listing fails transiently; query probe below validates access.
        pass

    adapter = SupabaseManagementDatabase(
        project_ref=clean_ref,
        project_name=project_name,
        get_token=lambda uid=current_user.id: _get_valid_access_token(uid),
        refresh_token_fn=lambda uid=current_user.id: _refresh_user_token(uid),
    )

    try:
        database_manager.connect_adapter(user_id=current_user.id, adapter=adapter)
        SchemaService.invalidate_cache(database=adapter, user_id=current_user.id)
        # Validate read access immediately so scope issues surface cleanly on connect.
        SchemaService(adapter, user_id=current_user.id).get_tables()
    except Exception as exc:
        database_manager.disconnect(user_id=current_user.id)
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=sanitize_log_message(str(exc)),
        ) from exc

    return {
        "success": True,
        "message": f"Connected to {project_name}.",
        "database": project_name,
        "provider": "supabase",
        "mode": "oauth",
    }
