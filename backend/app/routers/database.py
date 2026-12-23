import re as _re

from fastapi import APIRouter, Depends, HTTPException

from app.core.config import sanitize_log_message
from app.core.rate_limit import rate_limit_user_request
from app.dependencies.auth import get_current_active_user
from app.dependencies.database import (
    connect_user_database,
    disconnect_user_database,
    get_database_status,
)
from app.schemas.auth import UserResponse
from app.schemas.database import (
    DatabaseConnectionRequest,
    DatabaseConnectionResponse,
    DatabaseStatusResponse,
)
from app.services.schema_service import SchemaService
from basewise.database import DatabaseTimeoutError


_IPV6_UNREACHABLE_MESSAGE = (
    "Unable to reach the database server (IPv6/direct host may be unreachable on this network). "
    "If using Supabase, switch to the IPv4 Session Pooler URI (pooler.supabase.com:5432)."
)


def _sanitize_connection_error(detail: str) -> str:
    """Return a safe, non-leaky error message for database connection failures.

    Never echo raw connection URIs, passwords, credentials, or server IP addresses
    in API error responses.
    """
    cleaned = sanitize_log_message(detail)
    # Strip any remaining bare IP address patterns and hostnames that may leak internals.
    cleaned = _re.sub(r"\b\d{1,3}(?:\.\d{1,3}){3}\b", "[REDACTED_IP]", cleaned)
    return cleaned


router = APIRouter(
    prefix="/database",
    tags=["Database"]
)


@router.post(
    "/connect",
    response_model=DatabaseConnectionResponse
)
def connect_database(
    request: DatabaseConnectionRequest,
    current_user: UserResponse = Depends(get_current_active_user),
    _rate_limit: None = Depends(rate_limit_user_request),
):
    try:
        db = connect_user_database(
            database_url=request.database_url,
            user_id=current_user.id,
        )
        SchemaService.invalidate_cache(database=db, user_id=current_user.id)

        return DatabaseConnectionResponse(
            success=True,
            message="Database connected successfully"
        )

    except DatabaseTimeoutError:
        raise HTTPException(
            status_code=400,
            detail=_IPV6_UNREACHABLE_MESSAGE,
        )
    except Exception as e:
        raise HTTPException(
            status_code=400,
            detail=_sanitize_connection_error(str(e)),
        )


@router.get(
    "/status",
    response_model=DatabaseStatusResponse,
)
def database_status(
    current_user: UserResponse = Depends(get_current_active_user),
):
    status = get_database_status(user_id=current_user.id)
    connected = status["connected"]
    return DatabaseStatusResponse(
        connected=connected,
        message="Database connected" if connected else "Database is not connected",
        host=status.get("host"),
        database=status.get("database"),
        provider=status.get("provider"),
        mode=status.get("mode"),
    )


@router.post(
    "/disconnect",
    response_model=DatabaseConnectionResponse,
)
def disconnect_database(
    current_user: UserResponse = Depends(get_current_active_user),
):
    disconnect_user_database(user_id=current_user.id)
    return DatabaseConnectionResponse(
        success=True,
        message="Database disconnected successfully",
    )
