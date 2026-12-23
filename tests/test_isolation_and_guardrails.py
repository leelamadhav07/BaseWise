from unittest.mock import MagicMock

from fastapi.testclient import TestClient
import pytest

from app.dependencies import database as db_dep
from app.dependencies.auth import get_auth_service
from app.dependencies.database import validate_and_normalize_postgres_url
from app.main import app
from app.routers.history import get_history_service
from app.routers.query import get_query_service
from app.services.auth_service import AuthService
from app.services.history_service import HistoryService
from app.services.query_service import QueryService
from app.services.sql_execution_service import SQLExecutionService
from app.services.sql_safety_service import SQLSafetyService


class _FakeCursor:
    def __init__(self, description=None, rows=None):
        self.description = description
        self._rows = list(rows or [])
        self.rowcount = len(self._rows)

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return False

    def execute(self, sql, params=None):
        self._last = sql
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


class _FakeConnection:
    def __init__(self, cursor):
        self._cursor = cursor
        self.autocommit = False
        self.closed = 0

    def cursor(self):
        return self._cursor

    def commit(self):
        pass

    def rollback(self):
        pass

    def close(self):
        self.closed = 1


class _FakeUserDatabase:
    def __init__(self, url: str):
        self.database_url = url
        self.connection = None

    def connect(self):
        cursor = _FakeCursor(
            description=[("table_name",)],
            rows=[("books",)],
        )
        self.connection = _FakeConnection(cursor)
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


def test_validate_and_normalize_postgres_url_handles_raw_at_in_password():
    raw = "postgresql://postgres.ref:MyP@ss!123@aws-1-ap-south-1.pooler.supabase.com:6543/postgres"
    normalized = validate_and_normalize_postgres_url(raw)
    assert normalized == (
        "postgresql://postgres.ref:MyP%40ss%21123@aws-1-ap-south-1.pooler.supabase.com:6543/postgres"
    )

    with pytest.raises(ValueError, match="%40"):
        validate_and_normalize_postgres_url("postgresql://user:pass@bad host:5432/postgres")

    with pytest.raises(ValueError, match="Database URL is required"):
        validate_and_normalize_postgres_url("")


def test_per_user_database_isolation_and_logout_cleanup(client, monkeypatch, tmp_path):
    db_file = tmp_path / "per_user_db.db"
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

    monkeypatch.setattr(db_dep, "Database", _FakeUserDatabase)
    # Even if DATABASE_URL exists in env, un-connected users must NEVER silently inherit it
    monkeypatch.setenv("DATABASE_URL", "postgresql://env_user:env_pass@env_host:5432/env_db")

    app.dependency_overrides[get_auth_service] = lambda: auth_svc
    app.dependency_overrides[get_history_service] = lambda: history_svc
    app.dependency_overrides[get_query_service] = lambda: query_svc

    tokens_a = _register_and_login(client, "alice_db@example.com")
    tokens_b = _register_and_login(client, "bob_db@example.com")
    headers_a = {"Authorization": f"Bearer {tokens_a['access_token']}"}
    headers_b = {"Authorization": f"Bearer {tokens_b['access_token']}"}

    # Both start disconnected
    assert client.get("/database/status", headers=headers_a).json()["connected"] is False
    assert client.get("/database/status", headers=headers_b).json()["connected"] is False

    # Querying or inspecting schema without connecting returns 400 (no .env fallback)
    no_db_query = client.post("/query/", headers=headers_a, json={"question": "Show books"})
    assert no_db_query.status_code == 400
    assert "No active database connected" in no_db_query.json()["detail"]

    no_db_schema = client.get("/schema/", headers=headers_a)
    assert no_db_schema.status_code == 400
    assert "No active database connected" in no_db_schema.json()["detail"]

    no_db_refresh = client.post("/schema/refresh", headers=headers_a)
    assert no_db_refresh.status_code == 400
    assert "No active database connected" in no_db_refresh.json()["detail"]

    # User A connects with a password containing '@'
    conn_resp = client.post(
        "/database/connect",
        headers=headers_a,
        json={"database_url": "postgresql://postgres:P@ss@db.example.com:5432/postgres"},
    )
    assert conn_resp.status_code == 200
    assert client.get("/database/status", headers=headers_a).json()["connected"] is True

    # User B remains completely disconnected and still receives 400 on /schema/, /schema/refresh, and /query/
    assert client.get("/database/status", headers=headers_b).json()["connected"] is False
    assert client.get("/schema/", headers=headers_b).status_code == 400
    assert client.post("/schema/refresh", headers=headers_b).status_code == 400
    assert client.post("/query/", headers=headers_b, json={"question": "Show books"}).status_code == 400

    # User A explicit disconnect clears state and restores 400 enforcement
    disc_resp = client.post("/database/disconnect", headers=headers_a)
    assert disc_resp.status_code == 200
    assert client.get("/database/status", headers=headers_a).json()["connected"] is False
    assert client.post("/query/", headers=headers_a, json={"question": "Show books"}).status_code == 400

    # Re-connect User A before testing logout cleanup
    assert (
        client.post(
            "/database/connect",
            headers=headers_a,
            json={"database_url": "postgresql://postgres:P@ss@db.example.com:5432/postgres"},
        ).status_code
        == 200
    )

    # User A logs out -> active connection is closed and removed
    logout_resp = client.post(
        "/auth/logout",
        headers=headers_a,
        json={"refresh_token": tokens_a["refresh_token"]},
    )
    assert logout_resp.status_code == 200

    # User A logs back in -> starts cleanly in Not Connected state and cannot rerun while disconnected
    login_a2 = client.post(
        "/auth/login",
        json={"email": "alice_db@example.com", "password": "StrongPass1"},
    ).json()
    headers_a2 = {"Authorization": f"Bearer {login_a2['access_token']}"}
    assert (
        client.get(
            "/database/status",
            headers=headers_a2,
        ).json()["connected"]
        is False
    )

    history_svc.record_entry(
        user_id=login_a2["user"]["id"],
        question="Show books",
        sql="SELECT 1",
        safe=True,
        status="executed",
    )
    entries = client.get("/history/", headers=headers_a2).json()["items"]
    assert len(entries) == 1
    rerun_disconnected = client.post(f"/history/{entries[0]['id']}/rerun", headers=headers_a2)
    assert rerun_disconnected.status_code == 400
    assert "No active database connected" in rerun_disconnected.json()["detail"]


def test_ddl_prompts_return_blocked_ddl_message(client, monkeypatch, tmp_path):
    """DDL/natural-language schema-altering prompts must return the accurate blocked-DDL
    message, NOT the off-topic "doesn't appear to be a database query" message."""
    db_file = tmp_path / "ddl.db"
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

    monkeypatch.setattr(db_dep, "Database", _FakeUserDatabase)
    app.dependency_overrides[get_auth_service] = lambda: auth_svc
    app.dependency_overrides[get_history_service] = lambda: history_svc
    app.dependency_overrides[get_query_service] = lambda: query_svc

    tokens = _register_and_login(client, "ddl@example.com")
    headers = {"Authorization": f"Bearer {tokens['access_token']}"}

    assert (
        client.post(
            "/database/connect",
            headers=headers,
            json={"database_url": "postgresql://postgres:pass@db.example.com:5432/postgres"},
        ).status_code
        == 200
    )

    for ddl_question in [
        "Create a table leela",
        "change data type of quantity to double",
        "drop table orders",
        "alter table books add column hack text",
        "truncate table orders",
    ]:
        resp = client.post("/query/", headers=headers, json={"question": ddl_question})
        assert resp.status_code == 400, f"DDL prompt {ddl_question!r} did not return 400"
        detail = resp.json()["detail"]
        assert "Schema-modifying statements" in detail, f"Wrong message for {ddl_question!r}: {detail}"
        assert "doesn't appear to be a database query" not in detail

    mock_llm.generate_sql.assert_not_called()


def test_greeting_returns_database_scoped_assistant_reply(client, monkeypatch, tmp_path):
    """Greetings get a DB-scoped assistant reply and never execute SQL."""
    db_file = tmp_path / "offtopic2.db"
    auth_svc = AuthService(db_path=db_file)
    history_svc = HistoryService(db_path=db_file)

    monkeypatch.setattr(db_dep, "Database", _FakeUserDatabase)
    monkeypatch.setenv("GROQ_API_KEY", "test-dummy")

    from app.services.llm_service import LLMService

    llm_svc = LLMService()
    mock_exec = MagicMock()
    query_svc = QueryService(
        llm_service=llm_svc,
        sql_safety_service=SQLSafetyService(),
        sql_execution_service=mock_exec,
        history_service=history_svc,
    )

    app.dependency_overrides[get_auth_service] = lambda: auth_svc
    app.dependency_overrides[get_history_service] = lambda: history_svc
    app.dependency_overrides[get_query_service] = lambda: query_svc

    tokens = _register_and_login(client, "offtopic2@example.com")
    headers = {"Authorization": f"Bearer {tokens['access_token']}"}
    assert (
        client.post(
            "/database/connect",
            headers=headers,
            json={"database_url": "postgresql://postgres:pass@db.example.com:5432/postgres"},
        ).status_code
        == 200
    )

    resp = client.post("/query/", headers=headers, json={"question": "hello"})
    assert resp.status_code == 200
    payload = resp.json()
    assert payload["safe"] is True
    assert payload["route"] == "conversational"
    assert "books" in payload["answer"]
    mock_exec.execute.assert_not_called()


class _TimeoutDatabase:
    """Fake Database that raises DatabaseTimeoutError on connect (simulates IPv6/unreachable)."""

    def __init__(self, database_url: str):
        self.database_url = database_url
        self.connection = None

    def connect(self):
        from basewise.database import DatabaseTimeoutError

        raise DatabaseTimeoutError("could not translate host name: invalid IPv6 address")

    def is_connected(self):
        return False

    def close(self):
        pass


def test_unreachable_ipv6_db_returns_sanitized_session_pooler_message(client, monkeypatch, tmp_path):
    """IPv6/unreachable connection errors must return the sanitized Session Pooler
    guidance without leaking raw IPs, credentials, or stack traces."""
    db_file = tmp_path / "ipv6.db"
    auth_svc = AuthService(db_path=db_file)
    history_svc = HistoryService(db_path=db_file)

    monkeypatch.setattr(db_dep, "Database", _TimeoutDatabase)
    app.dependency_overrides[get_auth_service] = lambda: auth_svc
    app.dependency_overrides[get_history_service] = lambda: history_svc
    app.dependency_overrides[get_query_service] = lambda: QueryService(
        llm_service=MagicMock(),
        sql_safety_service=SQLSafetyService(),
        sql_execution_service=SQLExecutionService(),
        history_service=history_svc,
    )

    tokens = _register_and_login(client, "ipv6@example.com")
    headers = {"Authorization": f"Bearer {tokens['access_token']}"}

    # IPv6 direct-connection URI
    resp = client.post(
        "/database/connect",
        headers=headers,
        json={"database_url": "postgresql://postgres:SuperSecret123@[2001:db8::1]:5432/postgres"},
    )
    assert resp.status_code == 400
    detail = resp.json()["detail"]
    assert "Unable to reach the database server" in detail
    assert "Session Pooler" in detail
    assert "pooler.supabase.com:5432" in detail
    # No IP, credential, or stack-trace leakage
    assert "2001:db8" not in detail
    assert "::1" not in detail
    assert "SuperSecret123" not in detail
    assert "Traceback" not in detail
    assert "psycopg2" not in detail
    assert "OperationalError" not in detail


def test_conversational_prompt_not_logged_in_history(client, monkeypatch, tmp_path):
    db_file = tmp_path / "offtopic.db"
    auth_svc = AuthService(db_path=db_file)
    history_svc = HistoryService(db_path=db_file)

    monkeypatch.setattr(db_dep, "Database", _FakeUserDatabase)
    monkeypatch.setenv("GROQ_API_KEY", "test-dummy")

    from app.services.llm_service import LLMService

    llm_svc = LLMService()
    mock_exec = MagicMock()
    query_svc = QueryService(
        llm_service=llm_svc,
        sql_safety_service=SQLSafetyService(),
        sql_execution_service=mock_exec,
        history_service=history_svc,
    )

    app.dependency_overrides[get_auth_service] = lambda: auth_svc
    app.dependency_overrides[get_history_service] = lambda: history_svc
    app.dependency_overrides[get_query_service] = lambda: query_svc

    tokens = _register_and_login(client, "offtopic@example.com")
    headers = {"Authorization": f"Bearer {tokens['access_token']}"}
    assert (
        client.post(
            "/database/connect",
            headers=headers,
            json={"database_url": "postgresql://postgres:pass@db.example.com:5432/postgres"},
        ).status_code
        == 200
    )

    resp = client.post("/query/", headers=headers, json={"question": "hai"})
    assert resp.status_code == 200
    assert resp.json()["route"] == "conversational"
    mock_exec.execute.assert_not_called()
    assert client.get("/history/", headers=headers).json()["total"] == 0


def test_disconnected_query_returns_400(client, monkeypatch, tmp_path):
    """POST /query/ without an active database connection must return HTTP 400."""
    db_file = tmp_path / "disconn_query.db"
    auth_svc = AuthService(db_path=db_file)
    history_svc = HistoryService(db_path=db_file)
    monkeypatch.setattr(db_dep, "Database", _FakeUserDatabase)

    app.dependency_overrides[get_auth_service] = lambda: auth_svc
    app.dependency_overrides[get_history_service] = lambda: history_svc
    app.dependency_overrides[get_query_service] = lambda: QueryService(
        llm_service=MagicMock(),
        sql_safety_service=SQLSafetyService(),
        sql_execution_service=SQLExecutionService(),
        history_service=history_svc,
    )

    tokens = _register_and_login(client, "disconn_query@example.com")
    headers = {"Authorization": f"Bearer {tokens['access_token']}"}

    # No database connected -> 400
    resp = client.post("/query/", headers=headers, json={"question": "Show books"})
    assert resp.status_code == 400
    assert "No active database connected" in resp.json()["detail"]


def test_disconnected_confirm_returns_400(client, monkeypatch, tmp_path):
    """POST /query/confirm without an active database connection must return HTTP 400."""
    db_file = tmp_path / "disconn_confirm.db"
    auth_svc = AuthService(db_path=db_file)
    history_svc = HistoryService(db_path=db_file)
    monkeypatch.setattr(db_dep, "Database", _FakeUserDatabase)

    app.dependency_overrides[get_auth_service] = lambda: auth_svc
    app.dependency_overrides[get_history_service] = lambda: history_svc
    app.dependency_overrides[get_query_service] = lambda: QueryService(
        llm_service=MagicMock(),
        sql_safety_service=SQLSafetyService(),
        sql_execution_service=SQLExecutionService(),
        history_service=history_svc,
    )

    tokens = _register_and_login(client, "disconn_confirm@example.com")
    headers = {"Authorization": f"Bearer {tokens['access_token']}"}

    # No database connected -> 400 (even with a dummy confirmation token)
    resp = client.post(
        "/query/confirm",
        headers=headers,
        json={"confirmation_token": "dummy_token_12345"},
    )
    assert resp.status_code == 400
    assert "No active database connected" in resp.json()["detail"]


def test_disconnected_rerun_returns_400(client, monkeypatch, tmp_path):
    """POST /history/{id}/rerun without an active database connection must return HTTP 400."""
    db_file = tmp_path / "disconn_rerun.db"
    auth_svc = AuthService(db_path=db_file)
    history_svc = HistoryService(db_path=db_file)
    monkeypatch.setattr(db_dep, "Database", _FakeUserDatabase)

    app.dependency_overrides[get_auth_service] = lambda: auth_svc
    app.dependency_overrides[get_history_service] = lambda: history_svc
    app.dependency_overrides[get_query_service] = lambda: QueryService(
        llm_service=MagicMock(),
        sql_safety_service=SQLSafetyService(),
        sql_execution_service=SQLExecutionService(),
        history_service=history_svc,
    )

    tokens = _register_and_login(client, "disconn_rerun@example.com")
    headers = {"Authorization": f"Bearer {tokens['access_token']}"}

    # Record a history entry so we have a valid ID to rerun
    history_svc.record_entry(
        user_id=tokens["user"]["id"],
        question="Show books",
        sql="SELECT 1",
        safe=True,
        status="executed",
    )
    entries = client.get("/history/", headers=headers).json()["items"]
    assert len(entries) == 1

    # No database connected -> 400
    resp = client.post(f"/history/{entries[0]['id']}/rerun", headers=headers)
    assert resp.status_code == 400
    assert "No active database connected" in resp.json()["detail"]
