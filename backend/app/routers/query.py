from typing import Optional

from fastapi import APIRouter, Depends, HTTPException

from app.core.rate_limit import enforce_daily_llm_quota, rate_limit_user_request
from app.dependencies.auth import get_current_active_user
from app.dependencies.database import database_manager
from app.schemas.auth import UserResponse
from app.schemas.query import ConfirmQueryRequest, QueryRequest, QueryResponse
from app.services.query_service import QueryService


router = APIRouter(
    prefix="/query",
    tags=["Query"]
)

_query_service: Optional[QueryService] = None


def get_query_service() -> QueryService:
    global _query_service
    if _query_service is None:
        _query_service = QueryService()
    return _query_service


def _require_active_connection(user_id: int) -> None:
    """Reject requests when the user has no live, open database connection."""
    if not database_manager.is_connected(user_id):
        raise HTTPException(
            status_code=400,
            detail="No active database connected. Connect a PostgreSQL database before running or re-running queries.",
        )


@router.post("/", response_model=QueryResponse, response_model_exclude_none=True)
def process_query(
    request: QueryRequest,
    current_user: UserResponse = Depends(get_current_active_user),
    _rate_limit: None = Depends(rate_limit_user_request),
    _daily_quota: None = Depends(enforce_daily_llm_quota),
    service: QueryService = Depends(get_query_service),
):
    _require_active_connection(current_user.id)
    try:
        return service.process_question(
            request.question,
            user_id=current_user.id,
            use_context=request.use_context,
        )
    except HTTPException:
        raise
    except ValueError as e:
        raise HTTPException(
            status_code=400,
            detail=str(e),
        )
    except Exception as e:
        raise HTTPException(
            status_code=400,
            detail=f"Failed to process query: {str(e)}"
        )


@router.post("/confirm", response_model=QueryResponse, response_model_exclude_none=True)
def confirm_query(
    request: ConfirmQueryRequest,
    current_user: UserResponse = Depends(get_current_active_user),
    _rate_limit: None = Depends(rate_limit_user_request),
    service: QueryService = Depends(get_query_service),
):
    _require_active_connection(current_user.id)
    try:
        return service.confirm_query(request.confirmation_token, user_id=current_user.id)
    except LookupError as e:
        raise HTTPException(
            status_code=404,
            detail=str(e),
        )
    except HTTPException:
        raise
    except ValueError as e:
        raise HTTPException(
            status_code=400,
            detail=str(e),
        )
    except Exception as e:
        raise HTTPException(
            status_code=400,
            detail=f"Failed to confirm query: {str(e)}"
        )
