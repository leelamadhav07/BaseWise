from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from app.services import llm_service as llm_module
from app.services import query_service as query_service_module
from app.services.history_service import HistoryService
from app.services.llm_service import LLMService, _parse_sql_candidate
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
        max_sql_retries=0,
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
        max_sql_retries=0,
    )

    response = service.process_question("Any books with id -1?")

    mock_llm.generate_answer.assert_not_called()
    assert response["safe"] is True
    assert response["result"] == execution_result
    assert response["answer"] == "No matching rows were found for your query."


def test_process_question_unsafe_sql_short_circuits_execution(monkeypatch):
    _patch_dependencies(monkeypatch)
    mock_llm = MagicMock()
    mock_llm.generate_sql.return_value = "DROP TABLE users;"
    mock_exec = MagicMock()

    service = QueryService(
        llm_service=mock_llm,
        sql_safety_service=SQLSafetyService(),
        sql_execution_service=mock_exec,
        max_sql_retries=0,
    )

    response = service.process_question("Delete all books")

    mock_exec.execute.assert_not_called()
    mock_llm.generate_answer.assert_not_called()
    assert response["safe"] is False
    assert response["risk_score"] == 100
    assert response["risk_level"] == "blocked"
    assert response["sql"] == "DROP TABLE users;"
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
        max_sql_retries=0,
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
        max_sql_retries=0,
    )

    response = service.process_question("List book IDs")

    assert response["safe"] is True
    assert response["result"] == execution_result
    assert response["answer"] is None


def test_process_question_low_risk_insert_auto_executes(monkeypatch):
    fake_db, _ = _patch_dependencies(monkeypatch)
    mock_llm = MagicMock()
    mock_llm.generate_sql.return_value = "INSERT INTO books (title) VALUES ('Solaris') RETURNING id, title"
    mock_llm.generate_answer.return_value = "Inserted 1 book ('Solaris')."

    exec_result = {
        "columns": ["id", "title"],
        "rows": [[99, "Solaris"]],
        "row_count": 1,
        "truncated": False,
        "execution_time_ms": 3.5,
        "rows_affected": 1,
    }
    mock_exec = MagicMock()
    mock_exec.execute.return_value = exec_result

    service = QueryService(
        llm_service=mock_llm,
        sql_safety_service=SQLSafetyService(),
        sql_execution_service=mock_exec,
        auto_execute_max_risk=40,
        max_sql_retries=0,
    )
    response = service.process_question("Add Solaris to books")

    mock_exec.execute.assert_called_once_with(
        fake_db,
        "INSERT INTO books (title) VALUES ('Solaris') RETURNING id, title",
        is_mutation=True,
        max_commit_rows=50,
    )
    assert response["safe"] is True
    assert response["requires_confirmation"] is False
    assert response["risk_score"] == 25
    assert response["risk_level"] == "low"
    assert response["result"] == exec_result
    assert response["answer"] == "Inserted 1 book ('Solaris')."


def test_process_question_low_risk_insert_exceeding_max_auto_rows_requires_confirmation(monkeypatch):
    fake_db, _ = _patch_dependencies(monkeypatch)
    mock_llm = MagicMock()
    mock_llm.generate_sql.return_value = "INSERT INTO books (title) VALUES ('A'), ('B')"
    mock_exec = MagicMock()
    mock_exec.execute.return_value = {
        "columns": [],
        "rows": [],
        "row_count": 0,
        "truncated": False,
        "execution_time_ms": 5.0,
        "rows_affected": 75,
        "committed": False,
        "limit_exceeded": True,
    }

    service = QueryService(
        llm_service=mock_llm,
        sql_safety_service=SQLSafetyService(),
        sql_execution_service=mock_exec,
        auto_execute_max_risk=40,
        max_sql_retries=0,
    )
    response = service.process_question("Bulk add 75 books")

    mock_exec.execute.assert_called_once_with(
        fake_db,
        "INSERT INTO books (title) VALUES ('A'), ('B')",
        is_mutation=True,
        max_commit_rows=50,
    )
    mock_llm.generate_answer.assert_not_called()
    assert response["safe"] is True
    assert response["requires_confirmation"] is True
    assert response["confirmation_token"]
    assert response["estimated_rows_affected"] == 75
    assert response["result"] is None


def test_process_question_high_risk_dml_runs_dry_run_then_confirms(monkeypatch):
    fake_db, _ = _patch_dependencies(monkeypatch)
    mock_llm = MagicMock()
    sql = "DELETE FROM books WHERE id = 5 RETURNING id"
    mock_llm.generate_sql.return_value = sql
    mock_llm.generate_answer.return_value = "Deleted 1 book (id=5)."

    mock_exec = MagicMock()
    mock_exec.execute.side_effect = [
        {
            "columns": ["id"],
            "rows": [[5]],
            "row_count": 1,
            "truncated": False,
            "execution_time_ms": 2.1,
            "rows_affected": 1,
            "committed": False,
            "limit_exceeded": False,
        },
        {
            "columns": ["id"],
            "rows": [[5]],
            "row_count": 1,
            "truncated": False,
            "execution_time_ms": 2.4,
            "rows_affected": 1,
        },
    ]

    service = QueryService(
        llm_service=mock_llm,
        sql_safety_service=SQLSafetyService(),
        sql_execution_service=mock_exec,
        max_sql_retries=0,
    )
    staged = service.process_question("Delete book 5")

    assert staged["safe"] is True
    assert staged["risk_score"] == 75
    assert staged["risk_level"] == "high"
    assert staged["requires_confirmation"] is True
    assert staged["estimated_rows_affected"] == 1
    assert staged["result"] is None
    token = staged["confirmation_token"]
    assert token

    mock_exec.execute.assert_called_once_with(
        fake_db,
        sql,
        is_mutation=True,
        dry_run=True,
    )

    confirmed = service.confirm_query(token)
    assert mock_exec.execute.call_count == 2
    assert mock_exec.execute.call_args_list[1].args == (fake_db, sql)
    assert mock_exec.execute.call_args_list[1].kwargs == {"is_mutation": True}
    assert confirmed["requires_confirmation"] is False
    assert confirmed["result"]["rows_affected"] == 1
    assert confirmed["answer"] == "Deleted 1 book (id=5)."

    # Single-use token cannot be replayed
    with pytest.raises(ValueError, match="Invalid"):
        service.confirm_query(token)


def test_confirm_query_rejects_invalid_and_expired_tokens(monkeypatch):
    _patch_dependencies(monkeypatch)
    mock_llm = MagicMock()
    mock_llm.generate_sql.return_value = "UPDATE books SET title = 'New' WHERE id = 1"
    mock_exec = MagicMock()
    mock_exec.execute.return_value = {
        "columns": [],
        "rows": [],
        "row_count": 0,
        "truncated": False,
        "execution_time_ms": 1.0,
        "rows_affected": 1,
        "committed": False,
        "limit_exceeded": False,
    }

    now = [100.0]
    monkeypatch.setattr(query_service_module.time, "monotonic", lambda: now[0])

    service = QueryService(
        llm_service=mock_llm,
        sql_safety_service=SQLSafetyService(),
        sql_execution_service=mock_exec,
        confirmation_ttl_seconds=300,
    )
    staged = service.process_question("Update book 1")
    token = staged["confirmation_token"]

    with pytest.raises(ValueError, match="Invalid"):
        service.confirm_query("non-existent-token")

    now[0] = 401.0  # past 300s TTL
    with pytest.raises(ValueError, match="Invalid, expired"):
        service.confirm_query(token)


def test_mutation_zero_rows_affected_returns_deterministic_answer(monkeypatch):
    _patch_dependencies(monkeypatch)
    mock_llm = MagicMock()
    mock_llm.generate_sql.return_value = "INSERT INTO books (title) SELECT title FROM books WHERE id = -99"
    mock_exec = MagicMock()
    mock_exec.execute.return_value = {
        "columns": [],
        "rows": [],
        "row_count": 0,
        "truncated": False,
        "execution_time_ms": 1.0,
        "rows_affected": 0,
    }

    service = QueryService(
        llm_service=mock_llm,
        sql_safety_service=SQLSafetyService(),
        sql_execution_service=mock_exec,
        auto_execute_max_risk=100,
    )
    response = service.process_question("Copy missing book")
    mock_llm.generate_answer.assert_not_called()
    assert "No rows were affected" in response["answer"]


def test_self_correction_succeeds_and_sanitizes_db_error(monkeypatch):
    fake_db, _ = _patch_dependencies(monkeypatch)
    mock_llm = MagicMock()
    mock_llm.generate_sql.return_value = "SELECT wrong_col FROM books"
    mock_llm.fix_sql.return_value = "SELECT title FROM books"
    mock_llm.generate_answer.return_value = "Found 1 book."

    good_result = {
        "columns": ["title"],
        "rows": [["Dune"]],
        "row_count": 1,
        "truncated": False,
        "execution_time_ms": 2.0,
    }
    mock_exec = MagicMock()
    mock_exec.execute.side_effect = [
        SQLExecutionError(
            'column "wrong_col" does not exist on postgresql://user:secretpass@host:6543/postgres'
        ),
        good_result,
    ]

    service = QueryService(
        llm_service=mock_llm,
        sql_safety_service=SQLSafetyService(),
        sql_execution_service=mock_exec,
        max_sql_retries=2,
    )
    response = service.process_question("List book titles")

    assert response["safe"] is True
    assert response["sql"] == "SELECT title FROM books"
    assert response["retries_used"] == 1
    assert response["result"] == good_result
    assert response["answer"] == "Found 1 book."

    fix_kwargs = mock_llm.fix_sql.call_args.kwargs
    assert "secretpass" not in fix_kwargs["db_error"]
    assert "[REDACTED_DB_URL]" in fix_kwargs["db_error"]


def test_self_correction_stops_after_max_retries(monkeypatch):
    _patch_dependencies(monkeypatch)
    mock_llm = MagicMock()
    mock_llm.generate_sql.return_value = "SELECT bad1 FROM books"
    mock_llm.fix_sql.side_effect = ["SELECT bad2 FROM books", "SELECT bad3 FROM books"]

    mock_exec = MagicMock()
    mock_exec.execute.side_effect = SQLExecutionError("column does not exist")

    service = QueryService(
        llm_service=mock_llm,
        sql_safety_service=SQLSafetyService(),
        sql_execution_service=mock_exec,
        max_sql_retries=2,
    )
    response = service.process_question("List books")

    assert response["safe"] is True
    assert response["result"] is None
    assert response["retries_used"] == 2
    assert mock_exec.execute.call_count == 3
    assert mock_llm.fix_sql.call_count == 2


def test_self_correction_blocks_unsafe_and_gates_high_risk_repaired_sql(monkeypatch):
    fake_db, _ = _patch_dependencies(monkeypatch)

    # Case 1: Repaired SQL is unsafe DDL -> blocked and NEVER executed
    mock_llm_unsafe = MagicMock()
    mock_llm_unsafe.generate_sql.return_value = "SELECT bad_col FROM books"
    mock_llm_unsafe.fix_sql.return_value = "DROP TABLE users;"
    mock_exec_unsafe = MagicMock()
    mock_exec_unsafe.execute.side_effect = SQLExecutionError("column bad_col does not exist")

    svc_unsafe = QueryService(
        llm_service=mock_llm_unsafe,
        sql_safety_service=SQLSafetyService(),
        sql_execution_service=mock_exec_unsafe,
        max_sql_retries=2,
    )
    blocked_resp = svc_unsafe.process_question("Show books")
    assert blocked_resp["safe"] is False
    assert blocked_resp["risk_score"] == 100
    assert blocked_resp["retries_used"] == 1
    assert blocked_resp["result"] is None
    assert mock_exec_unsafe.execute.call_count == 1

    # Case 2: Repaired SQL is high-risk DELETE -> dry-run + requires_confirmation=True
    mock_llm_dml = MagicMock()
    mock_llm_dml.generate_sql.return_value = "SELECT bad_col FROM books"
    mock_llm_dml.fix_sql.return_value = "DELETE FROM books WHERE id = 1"
    mock_exec_dml = MagicMock()
    mock_exec_dml.execute.side_effect = [
        SQLExecutionError("column bad_col does not exist"),
        {
            "columns": [],
            "rows": [],
            "row_count": 0,
            "truncated": False,
            "execution_time_ms": 1.0,
            "rows_affected": 1,
            "committed": False,
            "limit_exceeded": False,
        },
    ]

    svc_dml = QueryService(
        llm_service=mock_llm_dml,
        sql_safety_service=SQLSafetyService(),
        sql_execution_service=mock_exec_dml,
        max_sql_retries=2,
    )
    gated_resp = svc_dml.process_question("Remove book 1")
    assert gated_resp["safe"] is True
    assert gated_resp["requires_confirmation"] is True
    assert gated_resp["confirmation_token"]
    assert gated_resp["retries_used"] == 1
    assert gated_resp["result"] is None
    mock_exec_dml.execute.assert_any_call(
        fake_db,
        "DELETE FROM books WHERE id = 1",
        is_mutation=True,
        dry_run=True,
    )


def test_delete_user_table_stages_pending_confirmation_never_auto_executes(monkeypatch):
    fake_db, _ = _patch_dependencies(
        monkeypatch,
        schema={
            "tables": {
                "company_details": {"columns": [{"name": "id", "type": "integer"}]},
            }
        },
    )
    mock_llm = MagicMock()
    mock_llm.generate_sql.return_value = "DROP TABLE company_details;"
    mock_exec = MagicMock()
    mock_exec.execute.return_value = {
        "columns": [],
        "rows": [],
        "row_count": 0,
        "truncated": False,
        "execution_time_ms": 1.0,
        "rows_affected": 0,
        "committed": False,
        "limit_exceeded": False,
    }

    service = QueryService(
        llm_service=mock_llm,
        sql_safety_service=SQLSafetyService(),
        sql_execution_service=mock_exec,
        max_sql_retries=0,
    )

    response = service.process_question(
        "delete company_details table permanently", user_id=1
    )

    assert response["safe"] is True
    assert response["risk_level"] == "high"
    assert response["requires_confirmation"] is True
    assert response["status"] == "pending_confirmation"
    assert "DROP TABLE company_details" in response["sql"]
    assert response["result"] is None
    # Staged for confirmation, never auto-executed: only a dry-run is issued.
    mock_exec.execute.assert_called_once_with(
        fake_db,
        "DROP TABLE company_details;",
        is_mutation=True,
        dry_run=True,
    )


def test_drop_internal_users_table_hard_blocked(monkeypatch):
    _patch_dependencies(monkeypatch)
    mock_llm = MagicMock()
    mock_llm.generate_sql.return_value = "DROP TABLE users;"
    mock_exec = MagicMock()

    service = QueryService(
        llm_service=mock_llm,
        sql_safety_service=SQLSafetyService(),
        sql_execution_service=mock_exec,
        max_sql_retries=0,
    )

    response = service.process_question("drop users table", user_id=1)

    assert response["safe"] is False
    assert response["risk_score"] == 100
    assert response["risk_level"] == "blocked"
    assert response["sql"] == "DROP TABLE users;"
    assert response["result"] is None
    mock_exec.execute.assert_not_called()


def test_create_table_never_uses_sample_table_and_never_auto_executes(monkeypatch):
    fake_db, _ = _patch_dependencies(monkeypatch)
    create_sql = "CREATE TABLE employee (id INTEGER PRIMARY KEY, name TEXT NOT NULL);"
    mock_llm = MagicMock()
    mock_llm.generate_sql.return_value = create_sql
    mock_exec = MagicMock()
    mock_exec.execute.return_value = {
        "columns": [],
        "rows": [],
        "row_count": 0,
        "truncated": False,
        "execution_time_ms": 1.0,
        "rows_affected": 0,
        "committed": False,
        "limit_exceeded": False,
    }

    service = QueryService(
        llm_service=mock_llm,
        sql_safety_service=SQLSafetyService(),
        sql_execution_service=mock_exec,
        max_sql_retries=0,
    )

    response = service.process_question("create a table named emplyee table", user_id=1)

    assert response["safe"] is True
    assert response["requires_confirmation"] is True
    assert response["status"] == "pending_confirmation"
    assert "sample_table" not in response["sql"]
    assert "employee" in response["sql"]
    assert response["result"] is None
    mock_exec.execute.assert_called_once_with(
        fake_db,
        create_sql,
        is_mutation=True,
        dry_run=True,
    )


def test_schema_cache_cleared_after_drop_ddl_succeeds(monkeypatch):
    fake_db = object()
    fake_schema_service = MagicMock()
    fake_schema_service.get_schema.return_value = {
        "tables": {"company_details": {"columns": [{"name": "id"}]}}
    }
    mock_schema_service_class = MagicMock()
    mock_schema_service_class.return_value = fake_schema_service
    mock_schema_service_class.invalidate_cache = MagicMock()
    monkeypatch.setattr(query_service_module, "get_database", lambda: fake_db)
    monkeypatch.setattr(query_service_module, "SchemaService", mock_schema_service_class)

    mock_llm = MagicMock()
    mock_llm.generate_sql_candidate.return_value = {
        "sql": "DROP TABLE company_details;",
        "explanation": "Drops the requested user table.",
        "confidence_p1": 0.95,
        "structured": True,
    }
    mock_llm.critique_sql.return_value = {
        "sql": "DROP TABLE company_details;",
        "confidence_p2": 0.9,
        "issues": [],
        "revised": False,
    }
    mock_exec = MagicMock()
    mock_exec.execute.return_value = {
        "columns": [],
        "rows": [],
        "row_count": 0,
        "truncated": False,
        "execution_time_ms": 1.0,
        "rows_affected": 0,
        "committed": False,
        "limit_exceeded": False,
    }

    service = QueryService(
        llm_service=mock_llm,
        sql_safety_service=SQLSafetyService(),
        sql_execution_service=mock_exec,
    )
    staged = service.process_question("drop table company details")
    assert staged["status"] == "pending_confirmation"
    token = staged["confirmation_token"]

    confirmed = service.confirm_query(token)
    assert confirmed["requires_confirmation"] is False

    mock_schema_service_class.invalidate_cache.assert_called()


def test_parse_sql_candidate_extracts_fenced_sql_from_non_json_text():
    content = (
        "Here is the DDL:\n"
        "```sql\nCREATE TABLE employee (empid INTEGER PRIMARY KEY, empname TEXT NOT NULL);\n```"
    )
    parsed = _parse_sql_candidate(content)
    assert parsed["sql"].startswith("CREATE TABLE")
    assert parsed["structured"] is False


def test_generate_sql_candidate_retries_on_empty_sql(monkeypatch):
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)

    llm = LLMService()
    valid_sql = "CREATE TABLE employee (empid INTEGER PRIMARY KEY, empname TEXT NOT NULL);"

    calls = []

    def fake_call(system_prompt, user_prompt):
        calls.append(user_prompt)
        if len(calls) == 1:
            # First attempt returns empty SQL (the bug scenario).
            return '{"sql": "", "explanation": "unsure of types", "confidence_p1": 0.5}', "groq", "test-model"
        # Retry with strict reminder returns valid SQL.
        return (
            '{"sql": "' + valid_sql + '", "explanation": "Inferred types.", "confidence_p1": 0.9}',
            "groq",
            "test-model",
        )

    monkeypatch.setattr(llm, "_call_with_fallback", fake_call)
    candidate = llm.generate_sql_candidate(
        "Create a table named emplyee table with columns empid, empname",
        {"tables": {}},
    )
    assert candidate["sql"] == valid_sql
    assert "employee" in candidate["sql"]
    assert "INTEGER" in candidate["sql"]
    assert "TEXT" in candidate["sql"]
    assert len(calls) == 2  # retried once
    assert "STRICT REMINDER" in calls[1]


def test_create_table_with_columns_infers_types_and_stages_pending_confirmation(monkeypatch):
    fake_db, _ = _patch_dependencies(
        monkeypatch,
        schema={"tables": {}},
    )
    create_sql = "CREATE TABLE employee (empid INTEGER PRIMARY KEY, empname TEXT NOT NULL);"
    mock_llm = MagicMock()
    mock_llm.generate_sql_candidate.return_value = {
        "sql": create_sql,
        "explanation": "Creates the employee table with inferred column types.",
        "confidence_p1": 0.95,
        "structured": True,
    }
    mock_llm.critique_sql.return_value = {
        "sql": create_sql,
        "confidence_p2": 0.9,
        "issues": [],
        "revised": False,
    }
    mock_exec = MagicMock()
    mock_exec.execute.return_value = {
        "columns": [],
        "rows": [],
        "row_count": 0,
        "truncated": False,
        "execution_time_ms": 1.0,
        "rows_affected": 0,
        "committed": False,
        "limit_exceeded": False,
    }

    service = QueryService(
        llm_service=mock_llm,
        sql_safety_service=SQLSafetyService(),
        sql_execution_service=mock_exec,
    )
    response = service.process_question(
        "Create a table named emplyee table with columns empid, empname", user_id=1
    )

    assert response["safe"] is True
    assert response["requires_confirmation"] is True
    assert response["status"] == "pending_confirmation"
    assert "sample_table" not in response["sql"]
    assert "CREATE TABLE employee" in response["sql"]
    assert "INTEGER" in response["sql"]
    assert "TEXT" in response["sql"]
    assert response["result"] is None
    # Staged for confirmation, never auto-executed: only a dry-run is issued.
    mock_exec.execute.assert_called_once_with(
        fake_db,
        create_sql,
        is_mutation=True,
        dry_run=True,
    )


def test_multi_turn_context_is_strictly_user_scoped(monkeypatch, tmp_path):
    _patch_dependencies(monkeypatch)
    history_svc = HistoryService(db_path=tmp_path / "context_history.db")
    history_svc.record_entry(
        user_id=101,
        question="Show orders",
        sql="SELECT * FROM orders",
        safe=True,
        status="executed",
    )
    history_svc.record_entry(
        user_id=101,
        question="Broken query",
        sql="SELECT broken",
        safe=True,
        status="error",
    )
    history_svc.record_entry(
        user_id=202,
        question="Show users",
        sql="SELECT * FROM users",
        safe=True,
        status="executed",
    )

    mock_llm = MagicMock()
    mock_llm.generate_sql.return_value = "SELECT * FROM orders WHERE status = 'pending'"
    mock_llm.generate_answer.return_value = "Done."
    mock_exec = MagicMock()
    mock_exec.execute.return_value = {
        "columns": ["id"],
        "rows": [[1]],
        "row_count": 1,
        "truncated": False,
        "execution_time_ms": 1.0,
    }

    service = QueryService(
        llm_service=mock_llm,
        sql_safety_service=SQLSafetyService(),
        sql_execution_service=mock_exec,
        history_service=history_svc,
    )

    # User 101 receives only User 101's successful context (never error entries or User 202)
    service.process_question("Filter those by pending status", user_id=101, use_context=True)
    ctx_101 = mock_llm.generate_sql.call_args.kwargs["conversation_context"]
    assert ctx_101 == [{"question": "Show orders", "sql": "SELECT * FROM orders"}]

    # use_context=False skips conversation_context
    mock_llm.generate_sql.reset_mock()
    service.process_question("List all books", user_id=101, use_context=False)
    assert "conversation_context" not in mock_llm.generate_sql.call_args.kwargs

    # User 202 never sees User 101's queries
    mock_llm.generate_sql.reset_mock()
    service.process_question("Filter those", user_id=202, use_context=True)
    ctx_202 = mock_llm.generate_sql.call_args.kwargs["conversation_context"]
    assert ctx_202 == [{"question": "Show users", "sql": "SELECT * FROM users"}]


def test_query_service_exposes_gemini_failover_provider_and_graceful_answer_fallback(monkeypatch):
    _patch_dependencies(monkeypatch)
    monkeypatch.setenv("GROQ_API_KEY", "gsk_dummy")
    monkeypatch.setenv("GEMINI_API_KEY", "gemini_dummy")

    class _RateLimit429(Exception):
        status_code = 429

    mock_groq = MagicMock()
    mock_groq.chat.completions.create.side_effect = _RateLimit429("429 token limit exceeded")
    monkeypatch.setattr(llm_module, "Groq", MagicMock(return_value=mock_groq))

    mock_gemini = MagicMock()
    mock_gemini.models.generate_content.side_effect = [
        SimpleNamespace(text="SELECT id FROM books"),
        SimpleNamespace(text="Found 1 book via Gemini."),
    ]
    monkeypatch.setattr(llm_module.genai, "Client", MagicMock(return_value=mock_gemini))

    mock_exec = MagicMock()
    mock_exec.execute.return_value = {
        "columns": ["id"],
        "rows": [[1]],
        "row_count": 1,
        "truncated": False,
        "execution_time_ms": 1.5,
    }

    service = QueryService(
        llm_service=LLMService(),
        sql_safety_service=SQLSafetyService(),
        sql_execution_service=mock_exec,
    )
    resp = service.process_question("List book IDs")

    assert resp["safe"] is True
    assert resp["llm_provider"] == "gemini"
    assert resp["llm_model"] == "gemini-2.5-flash"
    assert resp["answer"] == "Found 1 book via Gemini."

    # If both Groq and Gemini fail during generate_answer, query still returns result with answer=None
    mock_gemini.models.generate_content.side_effect = [
        SimpleNamespace(text="SELECT id FROM books"),
        RuntimeError("Gemini summarization failed"),
    ]
    service2 = QueryService(
        llm_service=LLMService(),
        sql_safety_service=SQLSafetyService(),
        sql_execution_service=mock_exec,
    )
    resp2 = service2.process_question("List book IDs")
    assert resp2["safe"] is True
    assert resp2["llm_provider"] == "gemini"
    assert resp2["result"]["rows"] == [[1]]
    assert resp2["answer"] is None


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
