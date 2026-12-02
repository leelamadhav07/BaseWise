from fastapi import APIRouter, Depends, HTTPException

from app.dependencies.auth import get_current_active_user
from app.schemas.auth import UserResponse
from app.schemas.database import (
    DatabaseConnectionRequest,
    DatabaseConnectionResponse,
    DatabaseStatusResponse,
)

from app.dependencies.database import (
    connect_user_database,
    disconnect_user_database,
    get_database_status,
)
from app.core.config import settings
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
    _current_user: UserResponse = Depends(get_current_active_user),
):

    try:
        db_url = request.database_url
        if not db_url or db_url == "string":
            db_url = settings.DATABASE_URL

        if not db_url:
            raise ValueError("No database URL provided and default DATABASE_URL is not set.")

        connect_user_database(db_url)
        SchemaService.invalidate_cache()

        return DatabaseConnectionResponse(
            success=True,
            message="Database connected successfully"
        )

    except Exception as e:
        raise HTTPException(
            status_code=400,
            detail=f"Database connection failed: {str(e)}"
        )


@router.get(
    "/status",
    response_model=DatabaseStatusResponse,
)
def database_status(
    _current_user: UserResponse = Depends(get_current_active_user),
):
    status = get_database_status()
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
    _current_user: UserResponse = Depends(get_current_active_user),
):
    disconnect_user_database()
    return DatabaseConnectionResponse(
        success=True,
        message="Database disconnected successfully",
    )