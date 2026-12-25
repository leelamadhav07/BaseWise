from unittest.mock import MagicMock

import pytest

from app.services import query_service as query_service_module
from app.services.chart_selector import select_chart
from app.services.chat_assistant import DatabaseChatAssistant
from app.services.intent_router import CONVERSATIONAL, OFF_TOPIC, classify_intent
from app.services.llm_service import _extract_sql_statement, _parse_sql_candidate
from app.services.query_service import QueryService
from app.services.schema_selector import SchemaSelector
from app.services.sql_execution_service import SQLExecutionError
from app.services.sql_safety_service import SQLSafetyService
from app.services.supabase_db_adapter import _SupabaseConnection


def test_schema_selector_matches_order_to_orders_and_skips_query_history():
    schema = {
        "tables": {
            "query_history": {
                "columns": [
                    {"name": "id", "type": "bigint"},
                    {"name": "question", "type": "text"},
                    {"name": "execution_time_ms", "type": "double precision"},
                    {"name": "created_at", "type": "timestamp"},
                ],
                "primary_keys": ["id"],
                "foreign_keys": [],
            },
            "refresh_tokens": {
                "columns": [
                    {"name": "id", "type": "bigint"},
                    {"name": "expires_at", "type": "timestamp"},
                ],
                "primary_keys": ["id"],
                "foreign_keys": [],
            },
            "users": {
                "columns": [
                    {"name": "id", "type": "bigint"},
                    {"name": "hashed_password", "type": "text"},
                ],
                "primary_keys": ["id"],
                "foreign_keys": [],
            },
            "orders": {
                "columns": [
                    {"name": "id", "type": "integer"},
                    {"name": "customer_id", "type": "integer"},
                    {"name": "total_amount", "type": "numeric"},
                    {"name": "order_date", "type": "date"},
                ],
                "primary_keys": ["id"],
                "foreign_keys": [
                    {
                        "column": "customer_id",
                        "references_table": "customers",
                        "references_column": "id",
                    }
                ],
            },
            "customers": {
                "columns": [
                    {"name": "id", "type": "integer"},
                    {"name": "name", "type": "text"},
                ],
                "primary_keys": ["id"],
                "foreign_keys": [],
            },
        }
    }

    result = SchemaSelector().select(schema, "Show daily total order value over time.")
    assert "orders" in result["selected_tables"]
    assert result["seed_tables"][0] == "orders"
    assert "query_history" not in result["selected_tables"]
    assert "refresh_tokens" not in result["selected_tables"]
    assert "users" not in result["selected_tables"]

    explicit = SchemaSelector().select(schema, "Show rows from query_history")
    assert "query_history" in explicit["selected_tables"]


def test_conversational_greeting_with_question_returns_null_sql_and_skips_db(monkeypatch):
    schema = {
        "tables": {
            "query_history": {"columns": [{"name": "id", "type": "bigint"}]},
            "users": {
                "columns": [
                    {"name": "id", "type": "bigint"},
                    {"name": "hashed_password", "type": "text"},
                ]
            },
            "orders": {"columns": [{"name": "id", "type": "integer"}]},
            "customers": {"columns": [{"name": "id", "type": "integer"}]},
        }
    }
    assert classify_intent("Hi, what can you do?") == CONVERSATIONAL

    fake_db = object()
    fake_schema = MagicMock()
    fake_schema.get_schema.return_value = schema
    monkeypatch.setattr(query_service_module, "get_database", lambda: fake_db)
    monkeypatch.setattr(query_service_module, "SchemaService", lambda db: fake_schema)

    mock_llm = MagicMock()
    mock_exec = MagicMock()
    service = QueryService(
        llm_service=mock_llm,
        sql_safety_service=SQLSafetyService(),
        sql_execution_service=mock_exec,
    )

    resp = service.process_question("Hi, what can you do?")
    assert resp["route"] == "conversational"
    assert resp["sql"] is None
    assert resp["result"] is None
    assert resp.get("chart_spec") is None
    assert "orders" in resp["answer"]
    assert "query_history" not in resp["answer"]
    assert "hashed_password" not in resp["answer"]
    mock_llm.generate_sql.assert_not_called()
    mock_exec.execute.assert_not_called()

    reply = DatabaseChatAssistant().respond("Hi, what can you do?", schema)
    assert all("query_history" not in s and "users" not in s for s in reply["suggestions"])


def test_chart_selector_coerces_numeric_and_comma_strings():
    line_spec = select_chart(
        ["order_date", "daily_total"],
        [
            ["2026-01-01", "5610.00"],
            ["2026-01-02", "4,200.50"],
        ],
    )
    assert line_spec is not None
    assert line_spec["type"] == "line"
    assert line_spec["x_key"] == "order_date"
    assert line_spec["y_keys"] == ["daily_total"]

    bar_spec = select_chart(
        ["region", "revenue"],
        [
            ["North", "123"],
            ["South", "456.75"],
        ],
    )
    assert bar_spec is not None
    assert bar_spec["type"] == "bar"


def test_oauth_create_table_stages_hitl_without_executing_write_endpoint(monkeypatch):
    class _FakeOAuthDb:
        connection_mode = "oauth"
        provider = "supabase"

    fake_db = _FakeOAuthDb()
    fake_schema = MagicMock()
    fake_schema.get_schema.return_value = {"tables": {"orders": {"columns": [{"name": "id"}]}}}
    monkeypatch.setattr(query_service_module, "get_database", lambda: fake_db)
    monkeypatch.setattr(query_service_module, "SchemaService", lambda db: fake_schema)

    mock_llm = MagicMock()
    mock_llm.generate_sql.return_value = (
        "CREATE TABLE regions_summary (region TEXT PRIMARY KEY, target_revenue NUMERIC);"
    )
    mock_exec = MagicMock()
    mock_exec.execute.side_effect = SQLExecutionError(
        "Write queries require the 'database:write' scope in your Supabase OAuth App settings."
    )

    service = QueryService(
        llm_service=mock_llm,
        sql_safety_service=SQLSafetyService(),
        sql_execution_service=mock_exec,
    )

    staged = service.process_question(
        "Create a table called regions_summary with region as text primary key and target_revenue as numeric.",
        user_id=7,
    )
    assert staged["requires_confirmation"] is True
    assert staged["status"] == "pending_confirmation"
    assert staged["confirmation_token"]
    assert staged["risk_level"] == "high"
    mock_exec.execute.assert_not_called()

    # Confirm fails gracefully with scope guidance and keeps HITL confirmation active
    confirmed = service.confirm_query(staged["confirmation_token"], user_id=7)
    assert confirmed["requires_confirmation"] is True
    assert confirmed["confirmation_token"]
    assert "Database: Read & Write" in confirmed["message"]


def test_pass1_rejects_placeholder_and_extracts_ddl_statements():
    with pytest.raises(ValueError):
        _parse_sql_candidate('{"sql": "SELECT 1", "confidence_p1": 0.99}')
    with pytest.raises(ValueError):
        _parse_sql_candidate("SELECT 1")
    with pytest.raises(ValueError):
        _parse_sql_candidate("I cannot help with that request.")

    assert _extract_sql_statement("Here is the statement:\nCREATE TABLE audit (id INT);").startswith(
        "CREATE TABLE"
    )
    parsed = _parse_sql_candidate("Here is the statement:\nCREATE TABLE audit (id INT);")
    assert parsed["structured"] is False
    assert parsed["sql"].startswith("CREATE TABLE")


def test_off_topic_prompt_is_deterministic_and_skips_schema_llm_and_execution(monkeypatch):
    assert classify_intent("Write me a Python script to scrape weather data.") == OFF_TOPIC
    schema = {
        "tables": {
            "orders": {
                "columns": [{"name": "id", "type": "integer"}],
                "primary_keys": ["id"],
                "foreign_keys": [],
            }
        }
    }
    fake_db = object()
    fake_schema = MagicMock()
    fake_schema.get_schema.return_value = schema
    monkeypatch.setattr(query_service_module, "get_database", lambda: fake_db)
    monkeypatch.setattr(query_service_module, "SchemaService", lambda db: fake_schema)

    mock_llm = MagicMock()
    mock_exec = MagicMock()
    service = QueryService(
        llm_service=mock_llm,
        sql_safety_service=SQLSafetyService(),
        sql_execution_service=mock_exec,
    )

    resp = service.process_question("Write me a Python script to scrape weather data.")
    assert resp["route"] == "off_topic"
    assert resp["sql"] is None
    assert resp["result"] is None
    assert resp["rows"] == []
    assert resp["columns"] == []
    assert resp.get("chart_spec") is None
    assert "database" in resp["answer"].lower()
    mock_llm.generate_sql.assert_not_called()
    mock_llm.generate_sql_candidate.assert_not_called()
    mock_exec.execute.assert_not_called()


def test_generation_failure_returns_honest_error_not_placeholder(monkeypatch):
    schema = {
        "tables": {
            "orders": {
                "columns": [{"name": "id", "type": "integer"}],
                "primary_keys": ["id"],
                "foreign_keys": [],
            }
        }
    }
    fake_db = object()
    fake_schema = MagicMock()
    fake_schema.get_schema.return_value = schema
    monkeypatch.setattr(query_service_module, "get_database", lambda: fake_db)
    monkeypatch.setattr(query_service_module, "SchemaService", lambda db: fake_schema)

    mock_llm = MagicMock()
    mock_llm.generate_sql.side_effect = ValueError("LLM returned an empty SQL response")
    mock_exec = MagicMock()
    service = QueryService(
        llm_service=mock_llm,
        sql_safety_service=SQLSafetyService(),
        sql_execution_service=mock_exec,
    )

    resp = service.process_question("List missing table")
    assert resp["status"] == "error"
    assert resp["sql"] is None
    assert resp["result"] is None
    assert resp["rows"] == []
    assert resp["columns"] == []
    assert resp.get("chart_spec") is None
    assert "empty SQL response" in resp["message"]
    mock_exec.execute.assert_not_called()


def test_supabase_cursor_executes_placeholder_query_through_real_adapter_path():
    calls = []

    class _FakeDatabase:
        def run_sql(self, sql, *, read_only=True):
            calls.append((sql, read_only))
            return [{"value": 1}]

    cursor = _SupabaseConnection(_FakeDatabase()).cursor()
    cursor.execute("SELECT 1")
    assert calls == [("SELECT 1", True)]
    assert cursor.fetchall() == [(1,)]
