from unittest.mock import MagicMock

import pytest

from app.services import query_service as query_service_module
from app.services.chart_selector import select_chart
from app.services.chat_assistant import DatabaseChatAssistant
from app.services.intent_router import (
    ARCHITECTURE_ADVISORY,
    CONVERSATIONAL,
    OFF_TOPIC,
    classify_intent,
)
from app.services.llm_service import (
    LLMService,
    _extract_sql_statement,
    _parse_sql_candidate,
)
from app.services.query_service import QueryService
from app.services.schema_selector import SchemaSelector, correct_identifiers, _collect_schema_names
from app.services.sql_execution_service import SQLExecutionError
from app.services.sql_safety_service import SQLSafetyService
from app.services.sql_validation import static_validate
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
    assert classify_intent("Write a Python script to scrape weather data.") == OFF_TOPIC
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

    resp = service.process_question("Write a Python script to scrape weather data.")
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


def test_create_table_with_new_table_name_stages_pending_confirmation(monkeypatch):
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

    create_sql = (
        "CREATE TABLE regions_summary "
        "(region TEXT PRIMARY KEY, target_revenue NUMERIC);"
    )
    mock_llm = MagicMock()
    mock_llm.generate_sql_candidate.return_value = {
        "sql": create_sql,
        "explanation": "Creates the requested brand-new table.",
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
    mock_exec.execute.side_effect = [
        {
            "columns": [],
            "rows": [],
            "row_count": 0,
            "truncated": False,
            "execution_time_ms": 1.0,
            "rows_affected": 0,
            "committed": False,
        },
        {
            "columns": [],
            "rows": [],
            "row_count": 0,
            "truncated": False,
            "execution_time_ms": 1.0,
            "rows_affected": 0,
        },
    ]

    service = QueryService(
        llm_service=mock_llm,
        sql_safety_service=SQLSafetyService(),
        sql_execution_service=mock_exec,
    )
    response = service.process_question(
        "Create a table called regions_summary with region as text primary key "
        "and target_revenue as numeric."
    )

    assert response["route"] == "full_pipeline"
    assert response["safe"] is True
    assert response["sql"] == create_sql
    assert response["status"] == "pending_confirmation"
    assert response["requires_confirmation"] is True
    assert response["confirmation_token"]
    assert "not permitted" not in response["message"].lower()
    assert "schema only includes" not in response["message"].lower()
    mock_exec.execute.assert_called_once_with(
        fake_db,
        create_sql,
        is_mutation=True,
        dry_run=True,
    )

    confirmed = service.confirm_query(response["confirmation_token"])
    assert mock_exec.execute.call_count == 2
    assert confirmed["safe"] is True
    assert mock_exec.execute.call_args_list[1].kwargs == {"is_mutation": True}


def test_llm_prompts_allow_new_table_ddl_and_use_architect_prompt(monkeypatch):
    captured = {}

    def fake_call(system_prompt, user_prompt):
        captured["system"] = system_prompt
        captured["user"] = user_prompt
        return (
            '{"sql": "CREATE TABLE regions_summary '
            '(region TEXT PRIMARY KEY, target_revenue NUMERIC);", '
            '"explanation": "Creates the requested table.", '
            '"confidence_p1": 0.93}',
            "groq",
            "test-model",
        )

    llm = LLMService(groq_api_key="test-key", gemini_api_key="")
    monkeypatch.setattr(llm, "_call_with_fallback", fake_call)
    candidate = llm.generate_sql_candidate(
        "Create a table called regions_summary with region as text primary key "
        "and target_revenue as numeric.",
        {"tables": {"orders": {"columns": [{"name": "id"}]}}},
    )
    assert candidate["sql"].startswith("CREATE TABLE regions_summary")
    ddl_prompt = captured["user"]
    assert "explicitly allowed" in ddl_prompt.lower()
    assert "brand-new table names" in ddl_prompt
    assert "CREATE INDEX" in ddl_prompt
    assert "Use ONLY tables and columns present" not in ddl_prompt
    assert "Never invent tables or columns" not in ddl_prompt
    assert "cannot be answered with the available tables" not in ddl_prompt

    def fake_advisory(system_prompt, user_prompt):
        captured["advisory_system"] = system_prompt
        captured["advisory_user"] = user_prompt
        return (
            "### Core Tables\n- `amazon_orders` ...\n"
            "### Recommended Indexes\n- B-tree ...\n"
            "### Production Trade-offs\n- Partitioning, audit logs, read replicas.\n"
            "### Relation to Your Current Schema\n- Connect to `orders`.",
            "groq",
            "test-model",
        )

    monkeypatch.setattr(llm, "_call_with_fallback", fake_advisory)
    advisory = llm.generate_architecture_advisory(
        "Suggest a production database design for amazon.in",
        {"tables": {"orders": {"columns": [{"name": "id"}]}}},
    )
    assert "### Core Tables" in advisory
    assert "Senior Production Database Architect" in captured["advisory_system"]
    advisory_prompt = captured["advisory_user"]
    assert "Core Tables" in advisory_prompt
    assert "Recommended Indexes" in advisory_prompt
    assert "Production Trade-offs" in advisory_prompt
    assert "partitioning" in advisory_prompt
    assert "GIN" in advisory_prompt
    assert "orders" in advisory_prompt


def test_architecture_advisory_route_returns_guidance_without_sql_or_execution(monkeypatch):
    prompt = (
        "so having a production level database containing relevant tables like "
        "amazon.in can you suggest me??"
    )
    assert classify_intent(prompt) == ARCHITECTURE_ADVISORY
    schema = {
        "tables": {
            "query_history": {
                "columns": [{"name": "id", "type": "bigint"}],
                "primary_keys": ["id"],
                "foreign_keys": [],
            },
            "orders": {
                "columns": [
                    {"name": "id", "type": "integer"},
                    {"name": "total_amount", "type": "numeric"},
                ],
                "primary_keys": ["id"],
                "foreign_keys": [],
            },
        }
    }
    fake_db = object()
    fake_schema = MagicMock()
    fake_schema.get_schema.return_value = schema
    monkeypatch.setattr(query_service_module, "get_database", lambda: fake_db)
    monkeypatch.setattr(query_service_module, "SchemaService", lambda db: fake_schema)

    guidance = (
        "### Core Tables\n"
        "- `customers` (`id` BIGINT PK, `email` TEXT UNIQUE)\n"
        "- `orders` (`id` BIGINT PK, `customer_id` BIGINT FK -> `customers.id`)\n"
        "### Recommended Indexes\n"
        "- Composite B-tree on `orders(customer_id, created_at)` for customer history.\n"
        "### Production Trade-offs\n"
        "- Partition `orders` by month, keep audit logs, use idempotency keys and read replicas."
    )
    mock_llm = MagicMock()
    mock_llm.generate_architecture_advisory.return_value = guidance
    mock_exec = MagicMock()
    service = QueryService(
        llm_service=mock_llm,
        sql_safety_service=SQLSafetyService(),
        sql_execution_service=mock_exec,
    )

    response = service.process_question(prompt)

    assert response["route"] == ARCHITECTURE_ADVISORY
    assert response["status"] == "advisory"
    assert response["safe"] is True
    assert response["answer"] == guidance
    assert response["message"] == ""
    assert response["sql"] is None
    assert response["result"] is None
    assert response["rows"] == []
    assert response["columns"] == []
    assert response.get("chart_spec") is None
    assert response["selected_tables"] == ["orders"]
    passed_schema = mock_llm.generate_architecture_advisory.call_args.kwargs["schema"]
    assert "orders" in passed_schema["tables"]
    assert "query_history" not in passed_schema["tables"]
    mock_llm.generate_sql.assert_not_called()
    mock_llm.generate_sql_candidate.assert_not_called()
    mock_llm.critique_sql.assert_not_called()
    mock_exec.execute.assert_not_called()


@pytest.mark.parametrize(
    "advisory_prompt",
    [
        "How should I design a production schema for an e-commerce app?",
        "Suggest improvements to my orders table",
        "How do I partition a large orders table?",
        "Recommend indexes for orders",
        "Best practices for RLS in PostgreSQL",
        "How can I optimize this slow query?",
        "Explain normalization vs denormalization",
    ],
)
def test_intent_router_detects_database_architecture_advisory(advisory_prompt):
    assert classify_intent(advisory_prompt) == ARCHITECTURE_ADVISORY


def test_off_topic_script_prompt_remains_off_topic():
    assert classify_intent("Write a Python script to scrape weather data.") == OFF_TOPIC

@pytest.mark.parametrize(
    "write_sql",
    [
        "CREATE TABLE regions_summary (region TEXT PRIMARY KEY, target_revenue NUMERIC);",
        "ALTER TABLE regions_summary ADD COLUMN note TEXT;",
        "CREATE INDEX idx_regions_summary_revenue ON regions_summary (target_revenue);",
        "INSERT INTO regions_summary (region, target_revenue) VALUES ('north', 100);",
        "UPDATE regions_summary SET target_revenue = 200 WHERE region = 'north';",
        "DELETE FROM regions_summary WHERE region = 'north';",
    ],
)
def test_static_validation_allows_new_table_names_for_hitl_writes(write_sql):
    schema = {
        "tables": {
            "orders": {
                "columns": [{"name": "id", "type": "integer"}],
                "primary_keys": ["id"],
                "foreign_keys": [],
            }
        }
    }
    result = static_validate(write_sql, schema)
    assert result["ok"] is True
    assert result["veto_reasons"] == []
    assert result["is_read"] is False


def test_static_validation_still_flags_unknown_table_on_reads():
    result = static_validate(
        "SELECT id FROM missing_table",
        {"tables": {"orders": {"columns": [{"name": "id"}]}}},
    )
    assert result["ok"] is False
    assert any("missing_table" in reason for reason in result["veto_reasons"])


# ---------------------------------------------------------------------------
# Bug 3: fuzzy table/column auto-correction
# ---------------------------------------------------------------------------


def test_correct_identifiers_fixes_misspelled_table_and_column():
    schema = {
        "tables": {
            "orders": {
                "columns": [
                    {"name": "id"},
                    {"name": "employee_name"},
                    {"name": "total_amount"},
                ],
                "primary_keys": ["id"],
                "foreign_keys": [],
            },
            "employees": {
                "columns": [{"name": "id"}, {"name": "employee_name"}, {"name": "salary"}],
                "primary_keys": ["id"],
                "foreign_keys": [],
            },
        }
    }
    result = correct_identifiers(
        "SELECT * FROM ordrs WHERE employe_name = 'x'", schema
    )
    assert result["corrected_question"] == "SELECT * FROM orders WHERE employee_name = 'x'"
    corrections = {(c["original"], c["corrected"], c["type"]) for c in result["corrections"]}
    assert ("ordrs", "orders", "table") in corrections
    assert ("employe_name", "employee_name", "column") in corrections


def test_correct_identifiers_leaves_unknown_without_close_match():
    schema = {"tables": {"orders": {"columns": [{"name": "id"}]}}}
    result = correct_identifiers("SELECT * FROM xyzzy", schema)
    assert result["corrected_question"] == "SELECT * FROM xyzzy"
    assert result["corrections"] == []


def test_correct_identifiers_excludes_internal_tables():
    schema = {
        "tables": {
            "orders": {"columns": [{"name": "id"}]},
            "query_history": {"columns": [{"name": "id"}, {"name": "question"}]},
        }
    }
    result = correct_identifiers("SELECT * FROM querry_histrry", schema)
    # query_history is internal; should not be a correction candidate.
    assert result["corrections"] == []


def test_repair_unknown_identifiers_substitutes_closest_column():
    service = QueryService(
        llm_service=MagicMock(),
        sql_safety_service=SQLSafetyService(),
        sql_execution_service=MagicMock(),
    )
    static_result = {
        "veto_reasons": [
            "Unknown column 'employe_name' is not in the connected schema."
        ]
    }
    schema = {
        "tables": {
            "employees": {
                "columns": [{"name": "id"}, {"name": "employee_name"}, {"name": "salary"}],
                "primary_keys": ["id"],
                "foreign_keys": [],
            }
        }
    }
    repaired = service._repair_unknown_identifiers(
        "SELECT employe_name FROM employees", static_result, schema
    )
    assert repaired == "SELECT employee_name FROM employees"


# ---------------------------------------------------------------------------
# Bug 2: schema cache invalidation after DDL
# ---------------------------------------------------------------------------


def test_ddl_execution_invalidates_schema_cache(monkeypatch):
    fake_db = object()
    fake_schema_service = MagicMock()
    fake_schema_service.get_schema.return_value = {
        "tables": {"orders": {"columns": [{"name": "id"}]}}
    }
    mock_schema_service_class = MagicMock()
    mock_schema_service_class.return_value = fake_schema_service
    mock_schema_service_class.invalidate_cache = MagicMock()
    monkeypatch.setattr(query_service_module, "get_database", lambda: fake_db)
    monkeypatch.setattr(query_service_module, "SchemaService", mock_schema_service_class)

    mock_llm = MagicMock()
    mock_llm.generate_sql_candidate.return_value = {
        "sql": "CREATE TABLE company_details (id INT PRIMARY KEY, name TEXT);",
        "explanation": "Creates the requested brand-new table.",
        "confidence_p1": 0.95,
        "structured": True,
    }
    mock_llm.critique_sql.return_value = {
        "sql": "CREATE TABLE company_details (id INT PRIMARY KEY, name TEXT);",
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
    }

    service = QueryService(
        llm_service=mock_llm,
        sql_safety_service=SQLSafetyService(),
        sql_execution_service=mock_exec,
    )
    staged = service.process_question("Create table company details")
    assert staged["status"] == "pending_confirmation"
    token = staged["confirmation_token"]

    confirmed = service.confirm_query(token)
    assert confirmed["requires_confirmation"] is False

    mock_schema_service_class.invalidate_cache.assert_called()


# ---------------------------------------------------------------------------
# Bug 1: architecture_advisory preserves newlines / GFM tables
# ---------------------------------------------------------------------------


def test_architecture_advisory_preserves_newlines_and_gfm_tables(monkeypatch):
    captured = {}

    def fake_call(system_prompt, user_prompt):
        captured["system"] = system_prompt
        captured["user"] = user_prompt
        return (
            "### Core Tables\n"
            "| Table | Key Columns |\n"
            "|---|---|\n"
            "| orders | id, total |\n",
            "groq",
            "test-model",
        )

    llm = LLMService(groq_api_key="test-key", gemini_api_key="")
    monkeypatch.setattr(llm, "_call_with_fallback", fake_call)
    advisory = llm.generate_architecture_advisory(
        "Suggest a production database design", {"tables": {"orders": {"columns": [{"name": "id"}]}}}
    )
    assert advisory == (
        "### Core Tables\n"
        "| Table | Key Columns |\n"
        "|---|---|\n"
        "| orders | id, total |"
    )
    assert "\n" in advisory
    # The backend prompt instructs GFM pipe tables with newlines between rows.
    user_prompt = captured["user"]
    assert "pipe tables" in user_prompt.lower()
    assert "newline" in user_prompt.lower()
    assert "|---|---|" in user_prompt.lower()

