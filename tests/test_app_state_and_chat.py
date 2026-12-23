from unittest.mock import MagicMock

import pytest

from app.core.app_state_db import (
    AppStateDatabase,
    ensure_sslmode,
    reset_app_state_pools,
    resolve_app_state_database,
    translate_sql,
)
from app.dependencies.database import NoActiveDatabaseError, database_manager
from app.services import query_service as query_service_module
from app.services.auth_service import (
    AuthService,
    DuplicateEmailError,
    auth_schema_statements,
)
from app.services.chat_assistant import (
    KIND_GREETING,
    KIND_OFF_TOPIC,
    KIND_SCHEMA_QA,
    DatabaseChatAssistant,
)
from app.services.history_service import HistoryService, history_schema_statements
from app.services.intent_router import CONVERSATIONAL, FULL_PIPELINE, SIMPLE_QUERY, classify_intent
from app.services.llm_service import OFF_TOPIC_ERROR_MESSAGE
from app.services.query_service import QueryService
from app.services.sql_execution_service import SQLExecutionService
from app.services.sql_safety_service import SQLSafetyService


# ---------------------------------------------------------------------------
# App-state repository abstraction
# ---------------------------------------------------------------------------


def test_translate_sql_converts_placeholders_and_escapes_percent():
    assert translate_sql("SELECT * FROM users WHERE id = ?;") == (
        "SELECT * FROM users WHERE id = %s;"
    )
    assert translate_sql("SELECT '?' AS marker, id FROM t WHERE id = ?;") == (
        "SELECT '?' AS marker, id FROM t WHERE id = %s;"
    )
    assert translate_sql("SELECT * FROM t WHERE name LIKE ?;") == (
        "SELECT * FROM t WHERE name LIKE %s;"
    )
    assert translate_sql("SELECT 100 % 7;", for_postgres=True) == "SELECT 100 %% 7;"
    assert translate_sql("SELECT * FROM t WHERE id = ?;", for_postgres=False) == (
        "SELECT * FROM t WHERE id = ?;"
    )


def test_ensure_sslmode_appends_require_once():
    assert ensure_sslmode("postgresql://u:p@host:5432/db") == (
        "postgresql://u:p@host:5432/db?sslmode=require"
    )
    assert ensure_sslmode("postgresql://u:p@host:5432/db?sslmode=disable") == (
        "postgresql://u:p@host:5432/db?sslmode=disable"
    )
    assert ensure_sslmode("postgresql://u:p@host:5432/db?application_name=x") == (
        "postgresql://u:p@host:5432/db?application_name=x&sslmode=require"
    )


def test_app_state_database_defaults_to_sqlite(monkeypatch, tmp_path):
    monkeypatch.delenv("APP_DATABASE_URL", raising=False)
    db = resolve_app_state_database(tmp_path / "state.db")
    assert db.is_postgres is False
    assert db.dialect == "sqlite"

    conn = db.connect()
    try:
        cursor = conn.execute("SELECT 1 AS value;")
        assert cursor.fetchone() == {"value": 1}
    finally:
        conn.close()


def test_app_state_database_uses_app_database_url(monkeypatch, tmp_path):
    monkeypatch.setenv("APP_DATABASE_URL", "postgresql://app:secret@db.example.com:5432/basewise")
    db = resolve_app_state_database(tmp_path / "state.db")
    assert db.is_postgres is True
    assert db.dialect == "postgres"


def test_explicit_sqlite_path_wins_over_app_database_url(monkeypatch, tmp_path):
    monkeypatch.setenv("APP_DATABASE_URL", "postgresql://app:secret@db.example.com:5432/basewise")
    db = resolve_app_state_database(tmp_path / "state.db", explicit_sqlite=True)
    assert db.is_postgres is False


def test_postgres_schema_statements_use_native_types():
    auth_pg = "\n".join(auth_schema_statements(True))
    assert "BIGSERIAL PRIMARY KEY" in auth_pg
    assert "TIMESTAMPTZ NOT NULL DEFAULT NOW()" in auth_pg
    assert "BOOLEAN" in auth_pg
    assert "AUTOINCREMENT" not in auth_pg

    auth_sqlite = "\n".join(auth_schema_statements(False))
    assert "AUTOINCREMENT" in auth_sqlite

    history_pg = "\n".join(history_schema_statements(True))
    assert "BIGSERIAL PRIMARY KEY" in history_pg
    assert "BOOLEAN NOT NULL" in history_pg
    assert "DOUBLE PRECISION" in history_pg


def test_sqlite_repository_round_trip(tmp_path):
    auth = AuthService(db_path=tmp_path / "state.db")
    user = auth.register_user(
        email="Repo@Example.com",
        full_name="Repo User",
        password="StrongPass1",
    )
    assert user["email"] == "repo@example.com"
    assert auth.authenticate_user("repo@example.com", "StrongPass1")["id"] == user["id"]
    with pytest.raises(DuplicateEmailError):
        auth.register_user(
            email="repo@example.com",
            full_name="Duplicate",
            password="StrongPass1",
        )

    history = HistoryService(db_path=tmp_path / "state.db")
    entry = history.record_entry(
        user_id=user["id"],
        question="Count books",
        sql="SELECT count(*) FROM books",
        safe=True,
        status="executed",
        row_count=1,
    )
    assert entry["id"] > 0
    listed = history.list_entries(user_id=user["id"])
    assert listed["total"] == 1
    assert history.get_entry(entry["id"], user_id=user["id"])["question"] == "Count books"
    assert history.delete_entry(entry["id"], user_id=user["id"]) is True
    assert history.list_entries(user_id=user["id"])["total"] == 0


def test_database_manager_never_falls_back_to_app_database_url(monkeypatch):
    monkeypatch.setenv("APP_DATABASE_URL", "postgresql://app:secret@db.example.com:5432/basewise")
    monkeypatch.setenv("DATABASE_URL", "postgresql://env:secret@env.example.com:5432/envdb")
    database_manager.reset()

    with pytest.raises(NoActiveDatabaseError):
        database_manager.get_database(user_id=None)
    with pytest.raises(NoActiveDatabaseError):
        database_manager.get_database(user_id=12345)


# ---------------------------------------------------------------------------
# Database-scoped conversational assistant
# ---------------------------------------------------------------------------

_CHAT_SCHEMA = {
    "tables": {
        "customers": {
            "columns": [
                {"name": "id", "type": "integer"},
                {"name": "full_name", "type": "text"},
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
    }
}


def test_chat_greeting_lists_capabilities_and_dynamic_examples():
    reply = DatabaseChatAssistant().respond("hi", _CHAT_SCHEMA)
    assert reply["kind"] == KIND_GREETING
    assert "customers" in reply["message"]
    assert "- Show the first 10 rows from customers" in reply["message"]
    assert len(reply["suggestions"]) == 3


def test_chat_schema_overview_uses_only_cached_metadata():
    reply = DatabaseChatAssistant().respond("what tables do we have?", _CHAT_SCHEMA)
    assert reply["kind"] == KIND_SCHEMA_QA
    assert "2 tables" in reply["message"]
    assert "customers" in reply["message"]
    assert "orders" in reply["message"]


def test_chat_explain_table_includes_columns_and_foreign_keys():
    reply = DatabaseChatAssistant().respond("explain the orders table", _CHAT_SCHEMA)
    assert reply["kind"] == KIND_SCHEMA_QA
    assert "total_amount" in reply["message"]
    assert "FK -> customers.id" in reply["message"]


def test_chat_relationship_question_maps_foreign_key():
    reply = DatabaseChatAssistant().respond(
        "how are customers and orders linked?", _CHAT_SCHEMA
    )
    assert reply["kind"] == KIND_SCHEMA_QA
    assert "orders.customer_id -> customers.id" in reply["message"]


def test_chat_column_concept_lookup():
    reply = DatabaseChatAssistant().respond(
        "what columns should I use for revenue?", _CHAT_SCHEMA
    )
    assert reply["kind"] == KIND_SCHEMA_QA
    assert "orders.total_amount" in reply["message"]


def test_chat_off_topic_is_refused_and_redirects_to_database():
    reply = DatabaseChatAssistant().respond("write a poem about clouds", _CHAT_SCHEMA)
    assert reply["kind"] == KIND_OFF_TOPIC
    assert "database" in reply["message"].lower()
    assert len(reply["message"].split(".")) <= 3


@pytest.mark.parametrize(
    "prompt",
    [
        "what tables do we have?",
        "explain the orders table",
        "how are customers and orders linked?",
        "what columns should I use for revenue?",
        "show tables",
    ],
)
def test_intent_router_routes_schema_qa_to_conversational(prompt):
    assert classify_intent(prompt) == CONVERSATIONAL


def test_intent_router_keeps_data_queries_out_of_chat():
    assert classify_intent("show first 10 rows from books") == SIMPLE_QUERY
    assert classify_intent("Show missing table") == SIMPLE_QUERY
    assert classify_intent("how many orders did we get") == FULL_PIPELINE


# ---------------------------------------------------------------------------
# QueryService conversational wiring
# ---------------------------------------------------------------------------


def _patch_query_dependencies(monkeypatch, schema):
    fake_db = object()
    fake_schema_service = MagicMock()
    fake_schema_service.get_schema.return_value = schema
    monkeypatch.setattr(query_service_module, "get_database", lambda: fake_db)
    monkeypatch.setattr(query_service_module, "SchemaService", lambda db: fake_schema_service)
    return fake_db


def test_query_service_answers_schema_question_without_executing_sql(monkeypatch):
    _patch_query_dependencies(monkeypatch, _CHAT_SCHEMA)
    mock_llm = MagicMock()
    mock_exec = MagicMock()

    service = QueryService(
        llm_service=mock_llm,
        sql_safety_service=SQLSafetyService(),
        sql_execution_service=mock_exec,
    )
    response = service.process_question("how are customers and orders linked?")

    assert response["route"] == "conversational"
    assert response["safe"] is True
    assert "orders.customer_id -> customers.id" in response["answer"]
    mock_llm.generate_sql.assert_not_called()
    mock_exec.execute.assert_not_called()


def test_query_service_refuses_off_topic_llm_sentinel_politely(monkeypatch):
    _patch_query_dependencies(monkeypatch, _CHAT_SCHEMA)
    mock_llm = MagicMock()
    mock_llm.generate_sql.side_effect = ValueError(OFF_TOPIC_ERROR_MESSAGE)
    mock_exec = MagicMock()

    service = QueryService(
        llm_service=mock_llm,
        sql_safety_service=SQLSafetyService(),
        sql_execution_service=mock_exec,
    )
    response = service.process_question("who won the cricket match?")

    assert response["safe"] is True
    assert "database" in response["answer"].lower()
    mock_exec.execute.assert_not_called()


def test_default_execution_service_caps_reads_at_100_rows():
    assert SQLExecutionService().max_rows == 100
