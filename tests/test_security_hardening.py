from unittest.mock import MagicMock

from fastapi.testclient import TestClient
import pytest

from app.core.config import sanitize_log_message, validate_startup_security
from app.dependencies import database as db_dep
from app.dependencies.auth import get_auth_service
from app.dependencies.database import database_manager
from app.main import app, create_app
from app.routers.history import get_history_service
from app.routers.query import get_query_service
from app.services.auth_service import AuthService
from app.services.history_service import HistoryService
from app.services.query_service import QueryService
from app.services.sql_execution_service import SQLExecutionService
from app.services.sql_safety_service import SQLSafetyService


class _FakeCursor:
    def __init__(self, description=None, rows=None):
        self.description = description or [("id",)]
        self._rows = list(rows or [(1,)])
        self.rowcount = len(self._rows)

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return False

    def execute(self, sql, params=None):
        lower = sql.lower()
        if "information_schema.tables" in lower:
            self._rows = [("books",)]
        elif "information_schema.columns" in lower:
            self._rows = [("books", "id", "integer", "NO")]
        elif "information_schema.table_constraints" in lower:
            self._rows = []
        else:
            self._rows = [(1,)]
        self.rowcount = len(self._rows)

    def fetchall(self):
        return self._rows

    def fetchmany(self, size):
        return self._rows[:size]

    def close(self):
        pass


class _FakeConn:
    def __init__(self):
        self.autocommit = False
        self.closed = 0

    def cursor(self):
        return _FakeCursor()

    def commit(self):
        pass

    def rollback(self):
        pass

    def close(self):
        self.closed = 1


class _FakeDB:
    def __init__(self, url: str):
        self.database_url = url
        self.connection = None

    def connect(self):
        self.connection = _FakeConn()
        return self.connection

    def is_connected(self):
        return self.connection is not None and self.connection.closed == 0

    def close(self):
        if self.connection:
            self.connection.close()
            self.connection = None


@pytest.fixture
def client():
    try:
        yield TestClient(app)
    finally:
        app.dependency_overrides.clear()


def _register_and_login(client: TestClient, email: str, password: str = "StrongPass1"):
    reg = client.post(
        "/auth/register",
        json={"email": email, "full_name": email.split("@")[0], "password": password},
    )
    assert reg.status_code == 201
    login = client.post("/auth/login", json={"email": email, "password": password})
    assert login.status_code == 200
    return login.json()


def test_security_headers_present_on_responses(client):
    resp = client.get("/health")
    assert resp.status_code == 200
    assert resp.headers["x-content-type-options"] == "nosniff"
    assert resp.headers["x-frame-options"] == "DENY"
    assert resp.headers["referrer-policy"] == "strict-origin-when-cross-origin"
    assert resp.headers["permissions-policy"] == "camera=(), microphone=(), geolocation=()"
    assert "frame-ancestors 'none'" in resp.headers["content-security-policy"]


def test_login_and_query_rate_limiting_returns_429(client, monkeypatch, tmp_path):
    db_file = tmp_path / "ratelimit.db"
    auth_svc = AuthService(db_path=db_file)
    history_svc = HistoryService(db_path=db_file)
    mock_llm = MagicMock()
    mock_llm.generate_sql.return_value = "SELECT 1"
    mock_llm.generate_answer.return_value = "Ok"

    query_svc = QueryService(
        llm_service=mock_llm,
        sql_safety_service=SQLSafetyService(),
        sql_execution_service=SQLExecutionService(),
        history_service=history_svc,
    )

    monkeypatch.setattr(db_dep, "Database", _FakeDB)
    monkeypatch.setenv("RATE_LIMIT_PER_MINUTE", "2")
    monkeypatch.setenv("DAILY_QUERY_LIMIT_PER_USER", "50")

    app.dependency_overrides[get_auth_service] = lambda: auth_svc
    app.dependency_overrides[get_history_service] = lambda: history_svc
    app.dependency_overrides[get_query_service] = lambda: query_svc

    tokens = _register_and_login(client, "ratelimit@example.com")
    headers = {"Authorization": f"Bearer {tokens['access_token']}"}
    assert (
        client.post(
            "/database/connect",
            headers=headers,
            json={"database_url": "postgresql://postgres:pass@db.example.com:5432/postgres"},
        ).status_code
        == 200
    )

    # First 2 queries succeed; 3rd within 60s hits per-user rate limit (429)
    assert client.post("/query/", headers=headers, json={"question": "Show books"}).status_code == 200
    assert client.post("/query/", headers=headers, json={"question": "Show books"}).status_code == 200
    limited = client.post("/query/", headers=headers, json={"question": "Show books"})
    assert limited.status_code == 429
    assert "Retry-After" in limited.headers

    # Auth brute-force rate limit (10/min)
    for _ in range(10):
        client.post("/auth/login", json={"email": "nobody@example.com", "password": "Wrong123"})
    auth_limited = client.post(
        "/auth/login", json={"email": "nobody@example.com", "password": "Wrong123"}
    )
    assert auth_limited.status_code == 429
    assert "Retry-After" in auth_limited.headers


def test_daily_llm_spend_cap_returns_429(client, monkeypatch, tmp_path):
    db_file = tmp_path / "quota.db"
    auth_svc = AuthService(db_path=db_file)
    history_svc = HistoryService(db_path=db_file)
    mock_llm = MagicMock()
    mock_llm.generate_sql.return_value = "SELECT 1"
    mock_llm.generate_answer.return_value = "Ok"

    query_svc = QueryService(
        llm_service=mock_llm,
        sql_safety_service=SQLSafetyService(),
        sql_execution_service=SQLExecutionService(),
        history_service=history_svc,
    )

    monkeypatch.setattr(db_dep, "Database", _FakeDB)
    monkeypatch.setenv("RATE_LIMIT_PER_MINUTE", "100")
    monkeypatch.setenv("DAILY_QUERY_LIMIT_PER_USER", "2")

    app.dependency_overrides[get_auth_service] = lambda: auth_svc
    app.dependency_overrides[get_history_service] = lambda: history_svc
    app.dependency_overrides[get_query_service] = lambda: query_svc

    tokens = _register_and_login(client, "quota@example.com")
    headers = {"Authorization": f"Bearer {tokens['access_token']}"}
    assert (
        client.post(
            "/database/connect",
            headers=headers,
            json={"database_url": "postgresql://postgres:pass@db.example.com:5432/postgres"},
        ).status_code
        == 200
    )

    assert client.post("/query/", headers=headers, json={"question": "Count books"}).status_code == 200
    assert client.post("/query/", headers=headers, json={"question": "Count books"}).status_code == 200
    capped = client.post("/query/", headers=headers, json={"question": "Count books"})
    assert capped.status_code == 429
    assert "Daily query limit" in capped.json()["detail"]


def test_idor_blocked_across_history_export_and_confirm(client, monkeypatch, tmp_path):
    db_file = tmp_path / "idor.db"
    auth_svc = AuthService(db_path=db_file)
    history_svc = HistoryService(db_path=db_file)
    mock_llm = MagicMock()
    mock_llm.generate_sql.return_value = "UPDATE books SET title = 'X' WHERE id = 1;"
    mock_llm.generate_answer.return_value = "Updated"

    query_svc = QueryService(
        llm_service=mock_llm,
        sql_safety_service=SQLSafetyService(),
        sql_execution_service=SQLExecutionService(),
        history_service=history_svc,
    )

    monkeypatch.setattr(db_dep, "Database", _FakeDB)
    app.dependency_overrides[get_auth_service] = lambda: auth_svc
    app.dependency_overrides[get_history_service] = lambda: history_svc
    app.dependency_overrides[get_query_service] = lambda: query_svc

    tokens_a = _register_and_login(client, "owner_a@example.com")
    tokens_b = _register_and_login(client, "attacker_b@example.com")
    headers_a = {"Authorization": f"Bearer {tokens_a['access_token']}"}
    headers_b = {"Authorization": f"Bearer {tokens_b['access_token']}"}

    # Register active connections for both users so route-level connection checks pass.
    # user_a connects via the /database/connect route below; user_b needs a direct registration.
    fake_db_b = _FakeDB("postgresql://fake:fake@localhost:5432/fake")
    fake_db_b.connect()
    database_manager._connections[tokens_b["user"]["id"]] = fake_db_b
    database_manager._urls[tokens_b["user"]["id"]] = "postgresql://fake:fake@localhost:5432/fake"

    assert (
        client.post(
            "/database/connect",
            headers=headers_a,
            json={"database_url": "postgresql://postgres:pass@db.example.com:5432/postgres"},
        ).status_code
        == 200
    )

    staged = client.post("/query/", headers=headers_a, json={"question": "Update book 1"}).json()
    token = staged["confirmation_token"]
    entry_id = client.get("/history/", headers=headers_a).json()["items"][0]["id"]

    assert client.get(f"/history/{entry_id}", headers=headers_b).status_code == 404
    assert client.get(f"/history/{entry_id}/export?format=csv", headers=headers_b).status_code == 404
    assert client.post(f"/history/{entry_id}/rerun", headers=headers_b).status_code == 404
    assert client.post("/query/confirm", headers=headers_b, json={"confirmation_token": token}).status_code == 404


def test_invalid_db_uri_schemes_and_oversized_payloads_rejected(client, tmp_path):
    db_file = tmp_path / "validation.db"
    auth_svc = AuthService(db_path=db_file)
    app.dependency_overrides[get_auth_service] = lambda: auth_svc

    tokens = _register_and_login(client, "validator@example.com")
    headers = {"Authorization": f"Bearer {tokens['access_token']}"}

    for bad_uri in ("file:///etc/passwd", "http://localhost:5432/db", "sqlite:///tmp/a.db"):
        resp = client.post("/database/connect", headers=headers, json={"database_url": bad_uri})
        assert resp.status_code == 422

    assert (
        client.post(
            "/database/connect",
            headers=headers,
            json={"database_url": "postgresql://user:pass@host:5432/" + ("a" * 1025)},
        ).status_code
        == 422
    )
    assert (
        client.post(
            "/query/",
            headers=headers,
            json={"question": "q" * 2001},
        ).status_code
        == 422
    )
    assert (
        client.post(
            "/auth/login",
            json={"email": "validator@example.com", "password": "p" * 129},
        ).status_code
        == 422
    )


def test_production_mode_disables_docs_rejects_weak_jwt_and_scrubs_logs(monkeypatch):
    monkeypatch.setenv("ENVIRONMENT", "production")
    monkeypatch.setenv("JWT_SECRET_KEY", "replace_with_at_least_32_character_random_secret_key")

    with pytest.raises(RuntimeError, match="JWT_SECRET_KEY"):
        validate_startup_security()

    monkeypatch.setenv("JWT_SECRET_KEY", "prod-very-strong-random-jwt-secret-key-2026!")
    prod_app = create_app()
    with TestClient(prod_app) as prod_client:
        assert prod_client.get("/docs").status_code == 404
        assert prod_client.get("/redoc").status_code == 404
        assert prod_client.get("/openapi.json").status_code == 404
        health = prod_client.get("/health")
        assert health.status_code == 200
        assert "strict-transport-security" in health.headers

    scrubbed = sanitize_log_message("connect failed: postgresql://postgres:SuperSecret123@db.internal:5432/prod")
    assert "SuperSecret123" not in scrubbed
    assert "postgresql://postgres:***@db.internal:5432/prod" in scrubbed
