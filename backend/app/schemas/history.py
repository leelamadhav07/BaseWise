from typing import Any, Optional
from pydantic import BaseModel, ConfigDict, Field


class HistoryEntrySummary(BaseModel):
    id: int
    user_id: Optional[int] = None
    question: str
    sql: Optional[str] = None
    safe: bool
    status: str
    risk_score: Optional[int] = None
    risk_level: Optional[str] = None
    row_count: Optional[int] = None
    rows_affected: Optional[int] = None
    execution_time_ms: Optional[float] = None
    retries_used: int = 0
    answer: Optional[str] = None
    message: Optional[str] = None
    created_at: str

    model_config = ConfigDict(from_attributes=True)


class HistoryEntryDetail(HistoryEntrySummary):
    result_preview: Optional[dict[str, Any]] = None

    model_config = ConfigDict(from_attributes=True)


class HistoryListResponse(BaseModel):
    items: list[HistoryEntrySummary] = Field(default_factory=list)
    total: int = 0
    limit: int = 20
    offset: int = 0
    has_more: bool = False

    model_config = ConfigDict(from_attributes=True)
