from typing import Optional
from pydantic import BaseModel, ConfigDict, Field, field_validator


class DatabaseConnectionRequest(BaseModel):
    database_url: Optional[str] = Field(
        default=None,
        max_length=1024,
        description="PostgreSQL connection URL (postgresql:// or postgres://).",
    )

    model_config = ConfigDict(extra="forbid")

    @field_validator("database_url")
    @classmethod
    def validate_postgres_scheme(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        cleaned = value.strip()
        if not cleaned:
            return None
        if "://" not in cleaned:
            raise ValueError(
                "Invalid PostgreSQL connection URL. Expected 'postgresql://' or 'postgres://'."
            )
        scheme = cleaned.split("://", 1)[0].lower()
        if scheme not in {"postgresql", "postgres"}:
            raise ValueError(
                "Only 'postgresql://' and 'postgres://' connection URLs are permitted."
            )
        return cleaned


class DatabaseConnectionResponse(BaseModel):
    success: bool
    message: str


class DatabaseStatusResponse(BaseModel):
    connected: bool
    message: str
    host: Optional[str] = None
    database: Optional[str] = None
    provider: Optional[str] = None
    mode: Optional[str] = None
