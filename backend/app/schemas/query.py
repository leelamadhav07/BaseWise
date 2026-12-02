from typing import Any, Optional
from pydantic import BaseModel, ConfigDict, Field


class QueryRequest(BaseModel):
    question: str
    use_context: bool = True


class ConfirmQueryRequest(BaseModel):
    confirmation_token: str


class QueryExecutionResult(BaseModel):
    columns: list[str] = Field(default_factory=list)
    rows: list[list[Any]] = Field(default_factory=list)
    row_count: int = 0
    truncated: bool = False
    execution_time_ms: Optional[float] = None
    rows_affected: Optional[int] = None


class QueryResponse(BaseModel):
    question: str
    sql: str
    safe: bool
    message: str
    result: Optional[QueryExecutionResult] = None
    answer: Optional[str] = None
    schema_: Optional[Any] = Field(default=None, alias="schema")
    risk_score: Optional[int] = None
    risk_level: Optional[str] = None
    risk_reasons: Optional[list[str]] = None
    requires_confirmation: bool = False
    confirmation_token: Optional[str] = None
    estimated_rows_affected: Optional[int] = None
    retries_used: int = 0
    llm_provider: Optional[str] = None
    llm_model: Optional[str] = None

    model_config = ConfigDict(populate_by_name=True)
