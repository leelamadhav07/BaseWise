from typing import Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Response

from app.core.rate_limit import enforce_daily_llm_quota, rate_limit_user_request
from app.dependencies.auth import get_current_active_user
from app.dependencies.database import database_manager
from app.routers.query import get_query_service
from app.schemas.auth import UserResponse
from app.schemas.history import HistoryEntryDetail, HistoryListResponse
from app.schemas.query import QueryResponse
from app.services.history_service import HistoryService
from app.services.query_service import QueryService, get_default_history_service


router = APIRouter(
    prefix="/history",
    tags=["History"],
)


def get_history_service() -> HistoryService:
    return get_default_history_service()


def _require_active_connection(user_id: int) -> None:
    """Reject requests when the user has no live, open database connection."""
    if not database_manager.is_connected(user_id):
        raise HTTPException(
            status_code=400,
            detail="No active database connected. Connect a PostgreSQL database before running or re-running queries.",
        )


@router.get("/", response_model=HistoryListResponse)
def list_history(
    limit: int = 20,
    offset: int = 0,
    search: Optional[str] = None,
    status: Optional[str] = None,
    current_user: UserResponse = Depends(get_current_active_user),
    history_service: HistoryService = Depends(get_history_service),
):
    return history_service.list_entries(
        limit=limit,
        offset=offset,
        search=search,
        status=status,
        user_id=current_user.id,
    )


@router.get("/{entry_id}", response_model=HistoryEntryDetail)
def get_history_entry(
    entry_id: int,
    current_user: UserResponse = Depends(get_current_active_user),
    history_service: HistoryService = Depends(get_history_service),
):
    entry = history_service.get_entry(entry_id, user_id=current_user.id)
    if entry is None:
        raise HTTPException(
            status_code=404,
            detail=f"History entry {entry_id} not found.",
        )
    return entry


@router.get("/{entry_id}/export")
def export_history_entry(
    entry_id: int,
    format: Literal["csv", "json"] = "csv",
    current_user: UserResponse = Depends(get_current_active_user),
    history_service: HistoryService = Depends(get_history_service),
):
    try:
        content, media_type, filename = history_service.export_entry_data(
            entry_id=entry_id,
            export_format=format,
            user_id=current_user.id,
        )
    except LookupError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))

    return Response(
        content=content,
        media_type=media_type,
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
        },
    )


@router.delete("/{entry_id}")
def delete_history_entry(
    entry_id: int,
    current_user: UserResponse = Depends(get_current_active_user),
    history_service: HistoryService = Depends(get_history_service),
):
    deleted = history_service.delete_entry(entry_id, user_id=current_user.id)
    if not deleted:
        raise HTTPException(
            status_code=404,
            detail=f"History entry {entry_id} not found.",
        )
    return {"deleted": True, "id": entry_id}


@router.post("/{entry_id}/rerun", response_model=QueryResponse, response_model_exclude_none=True)
def rerun_history_entry(
    entry_id: int,
    current_user: UserResponse = Depends(get_current_active_user),
    _rate_limit: None = Depends(rate_limit_user_request),
    _daily_quota: None = Depends(enforce_daily_llm_quota),
    service: QueryService = Depends(get_query_service),
):
    _require_active_connection(current_user.id)
    try:
        return service.rerun_history_entry(entry_id, user_id=current_user.id)
    except LookupError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(
            status_code=400,
            detail=f"Failed to rerun history entry: {str(e)}",
        )
