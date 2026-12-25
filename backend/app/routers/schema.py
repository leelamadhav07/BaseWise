from fastapi import APIRouter, Depends, HTTPException, Query

from app.dependencies.auth import get_current_active_user
from app.dependencies.database import (
    NoActiveDatabaseError,
    database_manager,
    get_database,
    resolve_user_database,
)
from app.schemas.auth import UserResponse
from app.services.schema_service import SchemaService
from basewise.database import DatabaseError


router = APIRouter(
    prefix="/schema",
    tags=["schema"]
)


def _require_active_connection(user_id: int) -> None:
    """Reject requests when the user has no live, open database connection."""
    if not database_manager.is_connected(user_id):
        raise HTTPException(
            status_code=400,
            detail="No active database connected. Connect a PostgreSQL database before running or re-running queries.",
        )


@router.get("/")
def get_schema(
    current_user: UserResponse = Depends(get_current_active_user),
    refresh: bool = Query(False, description="Bypass the schema cache and introspect the live database."),
):
    _require_active_connection(current_user.id)
    try:
        database = resolve_user_database(get_database, current_user.id)
        schema_service = SchemaService(database, user_id=current_user.id)
        if refresh:
            SchemaService.invalidate_cache(database=database, user_id=current_user.id)
            return schema_service.get_schema(force_refresh=True)
        return schema_service.get_schema()
    except (NoActiveDatabaseError, DatabaseError, ValueError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/refresh")
def refresh_schema(
    current_user: UserResponse = Depends(get_current_active_user),
):
    _require_active_connection(current_user.id)
    try:
        database = resolve_user_database(get_database, current_user.id)
        SchemaService.invalidate_cache(database=database, user_id=current_user.id)
        schema_service = SchemaService(database, user_id=current_user.id)
        return schema_service.get_schema(force_refresh=True)
    except (NoActiveDatabaseError, DatabaseError, ValueError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
