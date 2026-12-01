from fastapi import APIRouter, Depends

from app.dependencies.auth import get_current_active_user
from app.dependencies.database import get_database
from app.schemas.auth import UserResponse
from app.services.schema_service import SchemaService


router = APIRouter(
    prefix="/schema",
    tags=["schema"]
)


@router.get("/")
def get_schema(
    _current_user: UserResponse = Depends(get_current_active_user),
):
    database = get_database()
    schema_service = SchemaService(database)
    return schema_service.get_schema()


@router.post("/refresh")
def refresh_schema(
    _current_user: UserResponse = Depends(get_current_active_user),
):
    database = get_database()
    SchemaService.invalidate_cache(database)
    schema_service = SchemaService(database)
    return schema_service.get_schema(force_refresh=True)
