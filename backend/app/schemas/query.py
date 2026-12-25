from typing import Any, Optional
from pydantic import BaseModel, ConfigDict, Field, field_validator


class QueryRequest(BaseModel):
    question: str = Field(..., min_length=1, max_length=2000)
    use_context: bool = True

    model_config = ConfigDict(extra="forbid")

    @field_validator("question")
    @classmethod
    def validate_question(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Question cannot be empty.")
        return cleaned


class ConfirmQueryRequest(BaseModel):
    confirmation_token: str = Field(..., min_length=8, max_length=256)

    model_config = ConfigDict(extra="forbid")


class QueryExecutionResult(BaseModel):
    columns: list[str] = Field(default_factory=list)
    rows: list[list[Any]] = Field(default_factory=list)
    row_count: int = 0
    truncated: bool = False
    execution_time_ms: Optional[float] = None
    rows_affected: Optional[int] = None


class QueryResponse(BaseModel):
    question: str
    sql: Optional[str] = None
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
    route: Optional[str] = None
    selected_tables: Optional[list[str]] = None
    confidence: Optional[float] = None
    confidence_label: Optional[str] = None
    confidence_trace: Optional[dict[str, Any]] = None
    chart_spec: Optional[dict[str, Any]] = None
    status: Optional[str] = None
    rows: Optional[list[list[Any]]] = None
    columns: Optional[list[str]] = None

    model_config = ConfigDict(populate_by_name=True)
