from unittest.mock import MagicMock

import pytest

from app.services import query_service as query_service_module
from app.services.query_service import QueryService
from app.services.schema_service import SchemaService
from app.services.sql_execution_service import SQLExecutionError
from app.services.sql_safety_service import SQLSafetyService


def _patch_dependencies(monkeypatch, schema=None):
    fake_db = object()
    fake_schema_service = MagicMock()
    fake_schema_service.get_schema.return_value = schema or {
        "tables": {"books": {"columns": [{"name": "id", "type": "integer"}]}}
    }
    monkeypatch.setattr(query_service_module, "get_database", lambda: fake_db)
    monkeypatch.setattr(query_service_module, "SchemaService", lambda db: fake_schema_service)
    return fake_db, fake_schema_service


def test_process_question_safe_non_empty_calls_generate_answer(monkeypatch):
    fake_db, _ = _patch_dependencies(monkeypatch)
    mock_llm = MagicMock()
    mock_llm.generate_sql.return_value = "SELECT title FROM books"
    mock_llm.generate_answer.return_value = "Found 2 books."

    execution_result = {
        "columns": ["title"],
        "rows": [["Dune"], ["Foundation"]],
        "row_count": 2,
        "truncated": False,
        "execution_time_ms": 4.2,
    }
    mock_exec = MagicMock()
    mock_exec.execute.return_value = execution_result

    service = QueryService(
        llm_service=mock_llm,
        sql_safety_service=SQLSafetyService(),
        sql_execution_service=mock_exec,
    )

    response = service.process_question("List book titles")

    mock_exec.execute.assert_called_once_with(fake_db, "SELECT title FROM books")
    mock_llm.generate_answer.assert_called_once_with(
        question="List book titles",
        sql="SELECT title FROM books",
        result_preview={
            "columns": ["title"],
            "rows": [["Dune"], ["Foundation"]],
            "row_count": 2,
            "truncated": False,
        },
    )
    assert response["safe"] is True
    assert response["result"] == execution_result
    assert response["answer"] == "Found 2 books."


def test_process_question_zero_rows_skips_llm_generate_answer(monkeypatch):
    _patch_dependencies(monkeypatch)
    mock_llm = MagicMock()
    mock_llm.generate_sql.return_value = "SELECT title FROM books WHERE id = -1"

    execution_result = {
        "columns": ["title"],
        "rows": [],
        "row_count": 0,
        "truncated": False,
        "execution_time_ms": 1.1,
    }
    mock_exec = MagicMock()
    mock_exec.execute.return_value = execution_result

    service = QueryService(
        llm_service=mock_llm,
        sql_safety_service=SQLSafetyService(),
        sql_execution_service=mock_exec,
    )

    response = service.process_question("Any books with id -1?")

    mock_llm.generate_answer.assert_not_called()
    assert response["safe"] is True
    assert response["result"] == execution_result
    assert response["answer"] == "No matching rows were found for your query."


def test_process_question_unsafe_sql_short_circuits_execution(monkeypatch):
    _patch_dependencies(monkeypatch)
    mock_llm = MagicMock()
    mock_llm.generate_sql.return_value = "DROP TABLE books;"
    mock_exec = MagicMock()

    service = QueryService(
        llm_service=mock_llm,
        sql_safety_service=SQLSafetyService(),
        sql_execution_service=mock_exec,
    )

    response = service.process_question("Delete all books")

    mock_exec.execute.assert_not_called()
    mock_llm.generate_answer.assert_not_called()
    assert response["safe"] is False
    assert response["sql"] == "DROP TABLE books;"
    assert response["result"] is None
    assert response["answer"] is None
    assert response["message"]


def test_process_question_execution_error_returns_safe_true_with_none_result(monkeypatch):
    _patch_dependencies(monkeypatch)
    mock_llm = MagicMock()
    mock_llm.generate_sql.return_value = "SELECT * FROM missing_table"
    mock_exec = MagicMock()
    mock_exec.execute.side_effect = SQLExecutionError('relation "missing_table" does not exist')

    service = QueryService(
        llm_service=mock_llm,
        sql_safety_service=SQLSafetyService(),
        sql_execution_service=mock_exec,
    )

    response = service.process_question("Show missing table")

    mock_llm.generate_answer.assert_not_called()
    assert response["safe"] is True
    assert response["result"] is None
    assert response["answer"] is None
    assert 'relation "missing_table" does not exist' in response["message"]


def test_process_question_generate_answer_failure_falls_back_gracefully(monkeypatch):
    _patch_dependencies(monkeypatch)
    mock_llm = MagicMock()
    mock_llm.generate_sql.return_value = "SELECT id FROM books"
    mock_llm.generate_answer.side_effect = RuntimeError("Groq rate limit")

    execution_result = {
        "columns": ["id"],
        "rows": [[1], [2]],
        "row_count": 2,
        "truncated": False,
        "execution_time_ms": 2.0,
    }
    mock_exec = MagicMock()
    mock_exec.execute.return_value = execution_result

    service = QueryService(
        llm_service=mock_llm,
        sql_safety_service=SQLSafetyService(),
        sql_execution_service=mock_exec,
    )

    response = service.process_question("List book IDs")

    assert response["safe"] is True
    assert response["result"] == execution_result
    assert response["answer"] is None


class _FakeSchemaCursor:
    def __init__(self, responses, fail_on_call=None):
        self._responses = list(responses)
        self._fail_on_call = fail_on_call
        self._call_index = 0

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return False

    def execute(self, query, params=None):
        if self._fail_on_call is not None and self._call_index == self._fail_on_call:
            raise RuntimeError("introspection query failed")
        self._current = self._responses[self._call_index]
        self._call_index += 1

    def fetchall(self):
        return self._current


class _FakeSchemaConnection:
    def __init__(self, cursor):
        self._cursor = cursor
        self.commits = 0
        self.rollbacks = 0

    def cursor(self):
        return self._cursor

    def commit(self):
        self.commits += 1

    def rollback(self):
        self.rollbacks += 1


class _FakeSchemaDatabase:
    def __init__(self, connection):
        self.connection = connection


def test_schema_service_get_schema_commits_all_read_queries():
    cursor = _FakeSchemaCursor(
        responses=[
            [("books",), ("orders",)],
            [
                ("books", "id", "integer", "NO"),
                ("orders", "book_id", "integer", "YES"),
            ],
            [("orders", "book_id", "books", "id")],
        ]
    )
    conn = _FakeSchemaConnection(cursor)
    schema = SchemaService(_FakeSchemaDatabase(conn)).get_schema()

    assert conn.commits == 3
    assert conn.rollbacks == 0
    assert schema == {
        "tables": {
            "books": {
                "columns": [{"name": "id", "type": "integer", "nullable": False}],
                "primary_keys": [],
                "foreign_keys": [],
            },
            "orders": {
                "columns": [{"name": "book_id", "type": "integer", "nullable": True}],
                "primary_keys": [],
                "foreign_keys": [
                    {
                        "column": "book_id",
                        "references_table": "books",
                        "references_column": "id",
                    }
                ],
            },
        }
    }


def test_schema_service_rolls_back_on_error():
    cursor = _FakeSchemaCursor(responses=[[]], fail_on_call=0)
    conn = _FakeSchemaConnection(cursor)

    with pytest.raises(RuntimeError, match="introspection query failed"):
        SchemaService(_FakeSchemaDatabase(conn)).get_schema()

    assert conn.commits == 0
    assert conn.rollbacks == 1
