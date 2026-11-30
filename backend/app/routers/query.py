from typing import Optional

from fastapi import APIRouter, Depends, HTTPException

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


@router.post("/", response_model=QueryResponse, response_model_exclude_none=True)
def process_query(
    request: QueryRequest,
    service: QueryService = Depends(get_query_service),
):
    try:
        return service.process_question(request.question)
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(
            status_code=400,
            detail=f"Failed to process query: {str(e)}"
        )


@router.post("/confirm", response_model=QueryResponse, response_model_exclude_none=True)
def confirm_query(
    request: ConfirmQueryRequest,
    service: QueryService = Depends(get_query_service),
):
    try:
        return service.confirm_query(request.confirmation_token)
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
