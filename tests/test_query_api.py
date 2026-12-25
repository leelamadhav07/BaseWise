from datetime import datetime, timezone
from decimal import Decimal
import importlib
import json
import sys
from unittest.mock import MagicMock
from uuid import UUID

import dotenv
from fastapi.testclient import TestClient
from psycopg2.extras import NumericRange
import pytest

from app.dependencies.auth import get_current_active_user
from app.dependencies.database import database_manager
from app.main import app
from app.routers.query import get_query_service
from app.schemas.auth import UserResponse
from app.schemas.query import QueryExecutionResult, QueryResponse
from app.services import query_service as query_service_module
from app.services.query_service import QueryService
from app.services.sql_execution_service import SQLExecutionError, SQLExecutionService
from app.services.sql_safety_service import SQLSafetyService


class _FakeCursor:
    def __init__(self, description, rows, rowcount: int = -1):
        self.description = description
        self._rows = rows
        self.rowcount = rowcount

    def execute(self, sql):
        pass

    def fetchmany(self, size):
        return self._rows[:size]

    def close(self):
        pass


class _FakeConnection:
    def __init__(self, cursor):
        self._cursor = cursor
        self.autocommit = False
        self.commits = 0
        self.rollbacks = 0

    def cursor(self):
        return self._cursor

    def commit(self):
        self.commits += 1

    def rollback(self):
        self.rollbacks += 1


class _FakeDatabase:
    def __init__(self, connection):
        self.connection = connection

    def is_connected(self):
        return True


@pytest.fixture
def client():
    app.dependency_overrides[get_current_active_user] = lambda: UserResponse(
        id=1,
        email="analyst@example.com",
        full_name="Test Analyst",
        role="analyst",
        is_active=True,
        created_at="2026-01-01T00:00:00+00:00",
        updated_at="2026-01-01T00:00:00+00:00",
    )
    # Register an active connection for user 1 so route-level connection checks pass.
    database_manager._connections[1] = _FakeDatabase(_FakeConnection(_FakeCursor([], [])))
    database_manager._urls[1] = "postgresql://fake:fake@localhost:5432/fake"
    try:
        yield TestClient(app)
    finally:
        app.dependency_overrides.clear()
        database_manager._connections.clear()
        database_manager._urls.clear()


def test_app_main_imports_without_groq_api_key(monkeypatch):
    saved_modules = {
        name: sys.modules.pop(name)
        for name in ("app.main", "app.routers.query")
        if name in sys.modules
    }
    try:
        monkeypatch.setattr(dotenv, "load_dotenv", lambda *args, **kwargs: False)
        monkeypatch.delenv("GROQ_API_KEY", raising=False)

        fresh_main = importlib.import_module("app.main")
        fresh_query_router = importlib.import_module("app.routers.query")

        assert fresh_main.app is not None
        assert fresh_query_router._query_service is None
    finally:
        sys.modules.pop("app.main", None)
        sys.modules.pop("app.routers.query", None)
        sys.modules.update(saved_modules)


def test_post_query_returns_200_with_postgres_edge_types(client, monkeypatch):
    uid = UUID("12345678-1234-5678-1234-567812345678")
    dt = datetime(2026, 5, 1, 10, 15, 30, tzinfo=timezone.utc)
    num_range = NumericRange(1, 5, "[)")
    cursor = _FakeCursor(
        description=[
            ("price",),
            ("created_at",),
            ("uid",),
            ("payload",),
            ("bounds",),
            ("nan_val",),
            ("inf_val",),
        ],
        rows=[
            (
                Decimal("19.99"),
                dt,
                uid,
                memoryview(b"raw-data"),
                num_range,
                float("nan"),
                float("inf"),
            )
        ],
    )
    fake_db = _FakeDatabase(_FakeConnection(cursor))
    fake_schema_service = MagicMock()
    fake_schema_service.get_schema.return_value = {"tables": {"items": {"columns": []}}}

    monkeypatch.setattr(query_service_module, "get_database", lambda: fake_db)
    monkeypatch.setattr(query_service_module, "SchemaService", lambda db: fake_schema_service)

    mock_llm = MagicMock()
    mock_llm.generate_sql.return_value = "SELECT price, created_at, uid, payload, bounds, nan_val, inf_val FROM items"
    mock_llm.generate_answer.return_value = "Returned 1 item with price 19.99."

    service = QueryService(
        llm_service=mock_llm,
        sql_safety_service=SQLSafetyService(),
        sql_execution_service=SQLExecutionService(),
        auto_execute_max_risk=40,
    )
    app.dependency_overrides[get_query_service] = lambda: service

    response = client.post("/query/", json={"question": "Show item edge types"})

    assert response.status_code == 200
    payload = response.json()
    assert payload["question"] == "Show item edge types"
    assert payload["safe"] is True
    assert payload["answer"] == "Returned 1 item with price 19.99."
    assert payload["result"]["row_count"] == 1
    assert payload["result"]["truncated"] is False
    assert isinstance(payload["result"]["execution_time_ms"], float)
    assert payload["result"]["rows"] == [
        [
            "19.99",
            dt.isoformat(),
            str(uid),
            "raw-data",
            str(num_range),
            "NaN",
            "Infinity",
        ]
    ]


def test_post_query_unsafe_sql_omits_none_fields(client, monkeypatch):
    fake_db = _FakeDatabase(_FakeConnection(_FakeCursor([], [])))
    fake_schema_service = MagicMock()
    fake_schema_service.get_schema.return_value = {"tables": {}}

    monkeypatch.setattr(query_service_module, "get_database", lambda: fake_db)
    monkeypatch.setattr(query_service_module, "SchemaService", lambda db: fake_schema_service)

    mock_llm = MagicMock()
    mock_llm.generate_sql.return_value = "DELETE FROM books;"
    mock_exec = MagicMock()

    service = QueryService(
        llm_service=mock_llm,
        sql_safety_service=SQLSafetyService(),
        sql_execution_service=mock_exec,
    )
    app.dependency_overrides[get_query_service] = lambda: service

    response = client.post("/query/", json={"question": "Delete books"})

    assert response.status_code == 200
    payload = response.json()
    assert payload["safe"] is False
    assert payload["sql"] == "DELETE FROM books;"
    assert payload["risk_score"] == 100
    assert payload["risk_level"] == "blocked"
    assert payload["requires_confirmation"] is False
    assert "result" not in payload
    assert "answer" not in payload
    mock_exec.execute.assert_not_called()


def test_post_query_execution_error_returns_200_and_excludes_none_fields(client, monkeypatch):
    fake_db = _FakeDatabase(_FakeConnection(_FakeCursor([], [])))
    fake_schema_service = MagicMock()
    fake_schema_service.get_schema.return_value = {"tables": {}}

    monkeypatch.setattr(query_service_module, "get_database", lambda: fake_db)
    monkeypatch.setattr(query_service_module, "SchemaService", lambda db: fake_schema_service)

    mock_llm = MagicMock()
    mock_llm.generate_sql.return_value = "SELECT * FROM unknown_tbl"
    mock_exec = MagicMock()
    mock_exec.execute.side_effect = SQLExecutionError("Query timed out")

    service = QueryService(
        llm_service=mock_llm,
        sql_safety_service=SQLSafetyService(),
        sql_execution_service=mock_exec,
    )
    app.dependency_overrides[get_query_service] = lambda: service

    response = client.post("/query/", json={"question": "Run slow query"})

    assert response.status_code == 200
    payload = response.json()
    assert payload["safe"] is True
    assert "Query timed out" in payload["message"]
    assert "result" not in payload
    assert "answer" not in payload


def test_post_query_unhandled_service_exception_returns_400(client):
    mock_service = MagicMock()
    mock_service.process_question.side_effect = RuntimeError("unexpected service failure")
    app.dependency_overrides[get_query_service] = lambda: mock_service

    response = client.post("/query/", json={"question": "Trigger error"})

    assert response.status_code == 400
    assert "Failed to process query: unexpected service failure" in response.json()["detail"]


def test_post_query_invalid_payload_returns_422(client):
    response = client.post("/query/", json={})
    assert response.status_code == 422


def test_query_response_schema_alias_and_serialization():
    result = QueryExecutionResult(
        columns=["id"],
        rows=[[1], [2]],
        row_count=2,
        truncated=True,
        execution_time_ms=12.34,
    )

    by_field_name = QueryResponse(
        question="Q1",
        sql="SELECT id FROM t",
        safe=True,
        message="OK",
        result=result,
        answer="Found 2 rows.",
        schema_={"tables": {"t": {}}},
    )
    dumped = by_field_name.model_dump(by_alias=True)
    assert dumped["schema"] == {"tables": {"t": {}}}
    assert dumped["answer"] == "Found 2 rows."
    assert dumped["result"]["truncated"] is True
    assert dumped["result"]["execution_time_ms"] == 12.34

    by_alias = QueryResponse(
        question="Q2",
        sql="SELECT id FROM t",
        safe=True,
        message="OK",
        schema={"tables": {"u": {}}},
    )
    serialized = json.loads(by_alias.model_dump_json(by_alias=True))
    assert serialized["schema"] == {"tables": {"u": {}}}


def test_post_query_low_risk_insert_auto_commits(client, monkeypatch):
    cursor = _FakeCursor(description=[("id",), ("name",)], rows=[(7, "Alice")], rowcount=1)
    conn = _FakeConnection(cursor)
    fake_db = _FakeDatabase(conn)
    fake_schema_service = MagicMock()
    fake_schema_service.get_schema.return_value = {"tables": {"customers": {"columns": []}}}

    monkeypatch.setattr(query_service_module, "get_database", lambda: fake_db)
    monkeypatch.setattr(query_service_module, "SchemaService", lambda db: fake_schema_service)

    mock_llm = MagicMock()
    mock_llm.generate_sql.return_value = "INSERT INTO customers (name) VALUES ('Alice') RETURNING id, name"
    mock_llm.generate_answer.return_value = "Inserted 1 customer (Alice)."

    service = QueryService(
        llm_service=mock_llm,
        sql_safety_service=SQLSafetyService(),
        sql_execution_service=SQLExecutionService(),
        auto_execute_max_risk=40,
    )
    app.dependency_overrides[get_query_service] = lambda: service

    response = client.post("/query/", json={"question": "Add customer Alice"})

    assert response.status_code == 200
    payload = response.json()
    assert payload["safe"] is True
    assert payload["risk_score"] == 25
    assert payload["risk_level"] == "low"
    assert payload["requires_confirmation"] is False
    assert payload["result"]["rows_affected"] == 1
    assert payload["answer"] == "Inserted 1 customer (Alice)."
    assert conn.commits == 1
    assert conn.rollbacks == 0


def test_post_query_update_dry_run_and_confirm_endpoint(client, monkeypatch):
    cursor = _FakeCursor(description=[("id",), ("city",)], rows=[(1, "Pune")], rowcount=1)
    conn = _FakeConnection(cursor)
    fake_db = _FakeDatabase(conn)
    fake_schema_service = MagicMock()
    fake_schema_service.get_schema.return_value = {"tables": {"customers": {"columns": []}}}

    monkeypatch.setattr(query_service_module, "get_database", lambda: fake_db)
    monkeypatch.setattr(query_service_module, "SchemaService", lambda db: fake_schema_service)

    mock_llm = MagicMock()
    mock_llm.generate_sql.return_value = "UPDATE customers SET city = 'Pune' WHERE id = 1 RETURNING id, city"
    mock_llm.generate_answer.return_value = "Updated 1 customer record."

    service = QueryService(
        llm_service=mock_llm,
        sql_safety_service=SQLSafetyService(),
        sql_execution_service=SQLExecutionService(),
        auto_execute_max_risk=40,
    )
    app.dependency_overrides[get_query_service] = lambda: service

    stage_resp = client.post("/query/", json={"question": "Move customer 1 to Pune"})
    assert stage_resp.status_code == 200
    staged = stage_resp.json()
    assert staged["safe"] is True
    assert staged["risk_score"] == 50
    assert staged["risk_level"] == "medium"
    assert staged["requires_confirmation"] is True
    assert staged["estimated_rows_affected"] == 1
    assert "result" not in staged
    assert conn.rollbacks == 1
    assert conn.commits == 0

    confirm_resp = client.post(
        "/query/confirm",
        json={"confirmation_token": staged["confirmation_token"]},
    )
    assert confirm_resp.status_code == 200
    confirmed = confirm_resp.json()
    assert confirmed["requires_confirmation"] is False
    assert confirmed["result"]["rows_affected"] == 1
    assert confirmed["answer"] == "Updated 1 customer record."
    assert conn.commits == 1

    replay_resp = client.post(
        "/query/confirm",
        json={"confirmation_token": staged["confirmation_token"]},
    )
    assert replay_resp.status_code == 400
    assert "Invalid" in replay_resp.json()["detail"]


def test_post_query_confirm_invalid_token_returns_400(client, monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "test-dummy-key")
    service = QueryService(
        llm_service=MagicMock(),
        sql_safety_service=SQLSafetyService(),
        sql_execution_service=SQLExecutionService(),
    )
    app.dependency_overrides[get_query_service] = lambda: service

    resp = client.post("/query/confirm", json={"confirmation_token": "bogus-token"})
    assert resp.status_code == 400
    assert "Invalid" in resp.json()["detail"]


def test_post_query_self_correction_reports_retries_used(client, monkeypatch):
    cursor = _FakeCursor(description=[("title",)], rows=[("Dune",)], rowcount=1)
    fake_db = _FakeDatabase(_FakeConnection(cursor))
    fake_schema_service = MagicMock()
    fake_schema_service.get_schema.return_value = {"tables": {"books": {"columns": []}}}

    monkeypatch.setattr(query_service_module, "get_database", lambda: fake_db)
    monkeypatch.setattr(query_service_module, "SchemaService", lambda db: fake_schema_service)

    mock_llm = MagicMock()
    mock_llm.generate_sql.return_value = "SELECT bad_col FROM books"
    mock_llm.fix_sql.return_value = "SELECT title FROM books"
    mock_llm.generate_answer.return_value = "Found Dune."

    mock_exec = MagicMock()
    mock_exec.execute.side_effect = [
        SQLExecutionError('column "bad_col" does not exist'),
        {
            "columns": ["title"],
            "rows": [["Dune"]],
            "row_count": 1,
            "truncated": False,
            "execution_time_ms": 2.2,
        },
    ]

    service = QueryService(
        llm_service=mock_llm,
        sql_safety_service=SQLSafetyService(),
        sql_execution_service=mock_exec,
        max_sql_retries=2,
    )
    app.dependency_overrides[get_query_service] = lambda: service

    resp = client.post("/query/", json={"question": "Show book titles", "use_context": False})
    assert resp.status_code == 200
    body = resp.json()
    assert body["retries_used"] == 1
    assert body["sql"] == "SELECT title FROM books"
    assert body["result"]["rows"] == [["Dune"]]
