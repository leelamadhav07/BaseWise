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

    except Exception as e:
        raise HTTPException(
            status_code=400,
            detail=f"Database connection failed: {sanitize_log_message(str(e))}"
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
