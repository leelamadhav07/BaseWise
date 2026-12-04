from fastapi import APIRouter, Depends, HTTPException

from app.dependencies.auth import get_current_active_user
from app.dependencies.database import (
    NoActiveDatabaseError,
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


@router.get("/")
def get_schema(
    current_user: UserResponse = Depends(get_current_active_user),
):
    try:
        database = resolve_user_database(get_database, current_user.id)
        schema_service = SchemaService(database, user_id=current_user.id)
        return schema_service.get_schema()
    except (NoActiveDatabaseError, DatabaseError, ValueError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/refresh")
def refresh_schema(
    current_user: UserResponse = Depends(get_current_active_user),
):
    try:
        database = resolve_user_database(get_database, current_user.id)
        SchemaService.invalidate_cache(database=database, user_id=current_user.id)
        schema_service = SchemaService(database, user_id=current_user.id)
        return schema_service.get_schema(force_refresh=True)
    except (NoActiveDatabaseError, DatabaseError, ValueError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
