from unittest.mock import MagicMock

from fastapi.testclient import TestClient
import pytest

from app.dependencies.auth import get_current_active_user
from app.dependencies.database import database_manager
from app.main import app
from app.routers.history import get_history_service
from app.routers.query import get_query_service
from app.schemas.auth import UserResponse
from app.services import query_service as query_service_module
from app.services.history_service import HistoryService
from app.services.query_service import QueryService
from app.services.sql_execution_service import SQLExecutionError, SQLExecutionService
from app.services.sql_safety_service import SQLSafetyService


class _FakeCursor:
    def __init__(self, description=None, rows=None, rowcount: int = -1):
        self.description = description
        self._rows = list(rows or [])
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


def _setup_pipeline(monkeypatch, sql_sequence, answer="Operation succeeded.", cursor=None, exec_side_effect=None):
    fake_cursor = cursor or _FakeCursor(description=[("id",)], rows=[(1,)], rowcount=1)
    fake_conn = _FakeConnection(fake_cursor)
    fake_db = _FakeDatabase(fake_conn)
    fake_schema = MagicMock()
    fake_schema.get_schema.return_value = {"tables": {"books": {"columns": []}}}

    monkeypatch.setattr(query_service_module, "get_database", lambda: fake_db)
    monkeypatch.setattr(query_service_module, "SchemaService", lambda db: fake_schema)

    mock_llm = MagicMock()
    mock_llm.generate_sql.side_effect = list(sql_sequence)
    mock_llm.generate_answer.return_value = answer

    if exec_side_effect is not None:
        mock_exec = MagicMock()
        mock_exec.execute.side_effect = exec_side_effect
        exec_svc = mock_exec
    else:
        exec_svc = SQLExecutionService()

    return mock_llm, exec_svc, fake_conn


def test_automatic_recording_across_query_and_confirm_flows(client, monkeypatch, tmp_path):
    history_svc = HistoryService(db_path=tmp_path / "api_history.db")
    mock_llm, exec_svc, fake_conn = _setup_pipeline(
        monkeypatch,
        sql_sequence=[
            "SELECT id FROM books",
            "DELETE FROM books;",
            "UPDATE books SET title = 'Revised' WHERE id = 1 RETURNING id",
        ],
        answer="Done.",
    )
    query_svc = QueryService(
        llm_service=mock_llm,
        sql_safety_service=SQLSafetyService(),
        sql_execution_service=exec_svc,
        history_service=history_svc,
    )
    app.dependency_overrides[get_query_service] = lambda: query_svc
    app.dependency_overrides[get_history_service] = lambda: history_svc

    r1 = client.post("/query/", json={"question": "List book IDs"})
    assert r1.status_code == 200

    r2 = client.post("/query/", json={"question": "Remove all book records"})
    assert r2.status_code == 200
    assert r2.json()["safe"] is False

    r3 = client.post("/query/", json={"question": "Update book 1 title"})
    assert r3.status_code == 200
    staged = r3.json()
    assert staged["requires_confirmation"] is True
    assert fake_conn.rollbacks == 1

    r4 = client.post("/query/confirm", json={"confirmation_token": staged["confirmation_token"]})
    assert r4.status_code == 200
    assert r4.json()["result"]["rows_affected"] == 1

    history_resp = client.get("/history/?limit=10&offset=0")
    assert history_resp.status_code == 200
    data = history_resp.json()
    assert data["total"] == 4
    statuses = [item["status"] for item in data["items"]]
    assert statuses == ["confirmed", "confirmation_required", "blocked", "executed"]

    # Confirmation tokens must never be persisted inside SQLite history
    for item in data["items"]:
        detail_resp = client.get(f"/history/{item['id']}")
        assert detail_resp.status_code == 200
        assert staged["confirmation_token"] not in detail_resp.text


def test_history_recording_failure_is_non_blocking(client, monkeypatch):
    failing_history = MagicMock()
    failing_history.record_entry.side_effect = RuntimeError("SQLite disk I/O error")
    mock_llm, exec_svc, _ = _setup_pipeline(
        monkeypatch,
        sql_sequence=["SELECT id FROM books"],
        answer="Found 1 book.",
    )
    query_svc = QueryService(
        llm_service=mock_llm,
        sql_safety_service=SQLSafetyService(),
        sql_execution_service=exec_svc,
        history_service=failing_history,
    )
    app.dependency_overrides[get_query_service] = lambda: query_svc

    resp = client.post("/query/", json={"question": "List book IDs"})
    assert resp.status_code == 200
    assert resp.json()["result"]["rows"] == [[1]]
    assert resp.json()["answer"] == "Found 1 book."
    failing_history.record_entry.assert_called_once()


def test_history_list_detail_delete_and_404(client, tmp_path):
    history_svc = HistoryService(db_path=tmp_path / "api_history.db")
    e1 = history_svc.record_entry(
        user_id=1,
        question="Show 50% off books",
        sql="SELECT * FROM books WHERE discount = '50%'",
        safe=True,
        status="executed",
        row_count=1,
        result={"columns": ["id"], "rows": [[1]], "row_count": 1, "truncated": False},
    )
    history_svc.record_entry(
        user_id=1,
        question="Bad query",
        sql="SELECT * FROM missing",
        safe=True,
        status="error",
        message="table missing",
    )
    app.dependency_overrides[get_history_service] = lambda: history_svc

    filtered = client.get("/history/", params={"search": "50%", "status": "executed"})
    assert filtered.status_code == 200
    assert filtered.json()["total"] == 1
    assert filtered.json()["items"][0]["id"] == e1["id"]

    detail = client.get(f"/history/{e1['id']}")
    assert detail.status_code == 200
    assert detail.json()["result_preview"]["rows"] == [[1]]

    deleted = client.delete(f"/history/{e1['id']}")
    assert deleted.status_code == 200
    assert deleted.json() == {"deleted": True, "id": e1["id"]}

    assert client.get(f"/history/{e1['id']}").status_code == 404
    assert client.delete(f"/history/{e1['id']}").status_code == 404


def test_history_rerun_enforces_confirmation_for_high_risk_dml(client, monkeypatch, tmp_path):
    history_svc = HistoryService(db_path=tmp_path / "api_history.db")
    staged_entry = history_svc.record_entry(
        user_id=1,
        question="Delete book 1",
        sql="DELETE FROM books WHERE id = 1",
        safe=True,
        status="confirmed",
        risk_score=75,
        risk_level="high",
    )
    select_entry = history_svc.record_entry(
        user_id=1,
        question="List book IDs",
        sql="SELECT id FROM books",
        safe=True,
        status="executed",
        risk_score=5,
        risk_level="low",
    )

    mock_llm, exec_svc, fake_conn = _setup_pipeline(
        monkeypatch,
        sql_sequence=[
            "DELETE FROM books WHERE id = 1 RETURNING id",
            "SELECT id FROM books",
        ],
        answer="Found 1 book.",
    )
    query_svc = QueryService(
        llm_service=mock_llm,
        sql_safety_service=SQLSafetyService(),
        sql_execution_service=exec_svc,
        history_service=history_svc,
    )
    app.dependency_overrides[get_query_service] = lambda: query_svc
    app.dependency_overrides[get_history_service] = lambda: history_svc

    rerun_dml = client.post(f"/history/{staged_entry['id']}/rerun")
    assert rerun_dml.status_code == 200
    dml_body = rerun_dml.json()
    assert dml_body["safe"] is True
    assert dml_body["risk_score"] == 75
    assert dml_body["requires_confirmation"] is True
    assert dml_body["confirmation_token"]
    assert "result" not in dml_body
    assert fake_conn.rollbacks == 1
    assert fake_conn.commits == 0

    rerun_select = client.post(f"/history/{select_entry['id']}/rerun")
    assert rerun_select.status_code == 200
    assert rerun_select.json()["result"]["rows"] == [[1]]
    assert fake_conn.commits == 1

    missing_rerun = client.post("/history/99999/rerun")
    assert missing_rerun.status_code == 404


def test_execution_error_records_error_status(client, monkeypatch, tmp_path):
    history_svc = HistoryService(db_path=tmp_path / "api_history.db")
    mock_llm, exec_svc, _ = _setup_pipeline(
        monkeypatch,
        sql_sequence=["SELECT * FROM missing_tbl"],
        exec_side_effect=SQLExecutionError("relation missing_tbl does not exist"),
    )
    query_svc = QueryService(
        llm_service=mock_llm,
        sql_safety_service=SQLSafetyService(),
        sql_execution_service=exec_svc,
        history_service=history_svc,
    )
    app.dependency_overrides[get_query_service] = lambda: query_svc
    app.dependency_overrides[get_history_service] = lambda: history_svc

    resp = client.post("/query/", json={"question": "Show missing table"})
    assert resp.status_code == 200
    assert "does not exist" in resp.json()["message"]

    listed = client.get("/history/?status=error").json()
    assert listed["total"] == 1
    assert listed["items"][0]["status"] == "error"


def test_history_export_csv_formula_escaping_json_and_isolation(client, tmp_path):
    history_svc = HistoryService(db_path=tmp_path / "export_history.db")
    entry = history_svc.record_entry(
        user_id=1,
        question="Export risky formulas",
        sql="SELECT formula, note FROM sheet",
        safe=True,
        status="executed",
        row_count=2,
        result={
            "columns": ["formula", "+header"],
            "rows": [
                ["=SUM(A1:A2)", "+1+1"],
                ["-cmd|'/C calc'!A0", "@SUM(1,2)"],
            ],
            "row_count": 2,
            "truncated": False,
        },
    )
    empty_entry = history_svc.record_entry(
        user_id=1,
        question="Blocked query",
        sql="DROP TABLE books",
        safe=False,
        status="blocked",
    )
    other_user_entry = history_svc.record_entry(
        user_id=999,
        question="Other user query",
        sql="SELECT 1",
        safe=True,
        status="executed",
        row_count=1,
        result={"columns": ["c"], "rows": [[1]], "row_count": 1, "truncated": False},
    )
    app.dependency_overrides[get_history_service] = lambda: history_svc

    csv_resp = client.get(f"/history/{entry['id']}/export", params={"format": "csv"})
    assert csv_resp.status_code == 200
    assert f'filename="basewise_query_{entry["id"]}.csv"' in csv_resp.headers["content-disposition"]
    assert "text/csv" in csv_resp.headers["content-type"]
    csv_text = csv_resp.text
    assert "'=SUM(A1:A2)" in csv_text
    assert "'+1+1" in csv_text
    assert "'-cmd" in csv_text
    assert "'@SUM(1,2)" in csv_text
    assert "'+header" in csv_text

    json_resp = client.get(f"/history/{entry['id']}/export", params={"format": "json"})
    assert json_resp.status_code == 200
    assert f'filename="basewise_query_{entry["id"]}.json"' in json_resp.headers["content-disposition"]
    exported = json_resp.json()
    assert exported["question"] == "Export risky formulas"
    assert exported["sql"] == "SELECT formula, note FROM sheet"
    assert exported["columns"] == ["formula", "+header"]
    assert exported["row_count"] == 2
    assert "exported_at" in exported

    # Empty result -> 400; another user's entry or missing ID -> 404
    assert client.get(f"/history/{empty_entry['id']}/export").status_code == 400
    assert client.get(f"/history/{other_user_entry['id']}/export").status_code == 404
    assert client.get("/history/88888/export").status_code == 404
