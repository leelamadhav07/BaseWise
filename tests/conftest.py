import pytest

from app.core.rate_limit import reset_all_limiters
from app.dependencies.auth import get_auth_rate_limiter
from app.dependencies.database import database_manager
from app.services.schema_service import SchemaService


@pytest.fixture(autouse=True)
def isolated_test_env(monkeypatch, tmp_path):
    """Ensure every offline test uses isolated temp SQLite DBs, test JWT secret, and clean caches."""
    db_file = str(tmp_path / "test_history.db")
    monkeypatch.setenv("HISTORY_DB_PATH", db_file)
    monkeypatch.setenv("AUTH_DB_PATH", db_file)
    monkeypatch.delenv("APP_DATABASE_URL", raising=False)
    monkeypatch.setenv("APP_ENV", "test")
    monkeypatch.delenv("ENVIRONMENT", raising=False)
    monkeypatch.setenv("JWT_SECRET_KEY", "test-jwt-secret-key-at-least-32-chars-long")
    get_auth_rate_limiter().reset()
    reset_all_limiters()
    database_manager.reset()
    SchemaService.invalidate_cache()
