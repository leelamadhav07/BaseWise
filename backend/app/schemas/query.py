from typing import Any, Optional
from pydantic import BaseModel, ConfigDict, Field


class QueryRequest(BaseModel):
    question: str


class QueryExecutionResult(BaseModel):
    columns: list[str] = Field(default_factory=list)
    rows: list[list[Any]] = Field(default_factory=list)
    row_count: int = 0
    truncated: bool = False
    execution_time_ms: Optional[float] = None


class QueryResponse(BaseModel):
    question: str
    sql: str
    safe: bool
    message: str
    result: Optional[QueryExecutionResult] = None
    answer: Optional[str] = None
    schema_: Optional[Any] = Field(default=None, alias="schema")

    model_config = ConfigDict(populate_by_name=True)