from unittest.mock import MagicMock

import pytest

from app.services import query_service as query_service_module
from app.services.chart_selector import select_chart
from app.services.confidence import compute_confidence, confidence_label
from app.services.intent_router import (
    CONVERSATIONAL,
    FULL_PIPELINE,
    SIMPLE_QUERY,
    IntentRouter,
    classify_intent,
)
from app.services.query_service import QueryService
from app.services.schema_selector import SchemaSelector
from app.services.sql_execution_service import SQLExecutionError
from app.services.sql_safety_service import SQLSafetyService
from app.services.sql_validation import should_skip_pass2, static_validate


# ---------------------------------------------------------------------------
# Intent router
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("prompt", ["hi", "Hello!", "ok got it", "thanks", "   "])
def test_intent_router_conversational(prompt):
    assert IntentRouter().route(prompt) == CONVERSATIONAL


@pytest.mark.parametrize(
    "prompt",
    ["Show first 10 rows from books", "List orders", "select id from customers"],
)
def test_intent_router_simple_query(prompt):
    assert classify_intent(prompt) == SIMPLE_QUERY


@pytest.mark.parametrize(
    "prompt",
    [
        "how many orders did we get",
        "count orders per customer",
        "join orders and customers",
        "show me the sales trend by month",
        "delete order 5",
        "plot revenue by region",
    ],
)
def test_intent_router_full_pipeline(prompt):
    assert classify_intent(prompt) == FULL_PIPELINE


def test_intent_router_how_many_orders_is_not_simple_query():
    assert classify_intent("how many orders...") == FULL_PIPELINE


# ---------------------------------------------------------------------------
# Schema relevance selector
# ---------------------------------------------------------------------------


def _schema() -> dict:
    return {
        "tables": {
            "customers": {
                "columns": [
                    {"name": "id", "type": "integer"},
                    {"name": "full_name", "type": "text"},
                    {"name": "created_at", "type": "timestamp"},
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
            "order_items": {
                "columns": [
                    {"name": "id", "type": "integer"},
                    {"name": "order_id", "type": "integer"},
                    {"name": "product_id", "type": "integer"},
                    {"name": "quantity", "type": "integer"},
                ],
                "primary_keys": ["id"],
                "foreign_keys": [
                    {
                        "column": "order_id",
                        "references_table": "orders",
                        "references_column": "id",
                    },
                    {
                        "column": "product_id",
                        "references_table": "products",
                        "references_column": "id",
                    },
                ],
            },
            "products": {
                "columns": [
                    {"name": "id", "type": "integer"},
                    {"name": "name", "type": "text"},
                    {"name": "price", "type": "numeric"},
                ],
                "primary_keys": ["id"],
                "foreign_keys": [],
            },
            "audit_log": {
                "columns": [{"name": "id", "type": "integer"}, {"name": "event", "type": "text"}],
                "primary_keys": ["id"],
                "foreign_keys": [],
            },
            "payments": {
                "columns": [
                    {"name": "id", "type": "integer"},
                    {"name": "order_id", "type": "integer"},
                    {"name": "amount", "type": "numeric"},
                ],
                "primary_keys": ["id"],
                "foreign_keys": [
                    {
                        "column": "order_id",
                        "references_table": "orders",
                        "references_column": "id",
                    }
                ],
            },
        }
    }


def test_schema_selector_scores_keyword_matches():
    tables = _schema()["tables"]
    scores = SchemaSelector().score_tables(tables, ["customer"])
    assert scores["customers"] >= 1
    assert scores["orders"] >= 1
    assert scores["audit_log"] == 0


def test_schema_selector_keeps_top3_seeds_and_expands_one_hop_foreign_keys():
    result = SchemaSelector().select(_schema(), "payment audit product")
    assert len(result["seed_tables"]) == 3
    assert result["seed_tables"] == ["audit_log", "order_items", "payments"]
    assert "orders" in result["selected_tables"]
    assert "products" in result["selected_tables"]


def test_schema_selector_uses_recent_conversation_history():
    history = [{"question": "show payments", "sql": "SELECT * FROM payments"}]
    result = SchemaSelector().select(_schema(), "now filter those", history)
    assert "payments" in result["selected_tables"]


def test_schema_selector_fallback_keeps_full_schema_for_small_databases():
    tables = {f"t{index}": {"columns": [{"name": "id"}]} for index in range(5)}
    result = SchemaSelector().select({"tables": tables}, "zzz unrelated")
    assert result["selected_tables"] == list(tables)


def test_schema_selector_fallback_keeps_top6_tables_by_row_count():
    tables = {f"t{index}": {"columns": [{"name": "id"}]} for index in range(12)}
    row_counts = {f"t{index}": index for index in range(12)}
    result = SchemaSelector().select({"tables": tables}, "zzz unrelated", row_counts=row_counts)
    assert result["selected_tables"] == [f"t{index}" for index in (11, 10, 9, 8, 7, 6)]


def test_schema_selector_enforces_char_budget_and_keeps_keys_and_dates():
    wide_table = {
        "columns": [
            {"name": "id", "type": "integer"},
            {"name": "fk_id", "type": "integer"},
            {"name": "created_at", "type": "timestamp"},
        ]
        + [{"name": f"description_{index}", "type": "text"} for index in range(200)],
        "primary_keys": ["id"],
        "foreign_keys": [
            {"column": "fk_id", "references_table": "other", "references_column": "id"}
        ],
    }
    schema = {
        "tables": {
            "wide": wide_table,
            "other": {"columns": [{"name": "id"}], "primary_keys": ["id"], "foreign_keys": []},
        }
    }
    result = SchemaSelector(char_budget=1000).select(schema, "wide")
    rendered = str(result["schema"])
    assert len(rendered) <= 1000
    assert result["truncated"] is True
    kept = {column["name"] for column in result["schema"]["tables"]["wide"]["columns"]}
    assert {"id", "fk_id", "created_at"}.issubset(kept)
    assert len(kept) < 203
    assert "description_199" not in kept


# ---------------------------------------------------------------------------
# Composite confidence
# ---------------------------------------------------------------------------


def test_confidence_skipped_review_formula():
    trace = compute_confidence(p1=0.8, execution_succeeded=True, review_skipped=True)
    assert trace["e"] == 1.0
    assert trace["p2"] is None
    assert trace["score"] == 0.86
    assert trace["label"] == "high"
    assert trace["weights"] == {"p1": 0.7, "e": 0.3}
    assert trace["review_skipped"] is True


def test_confidence_full_review_formula():
    trace = compute_confidence(p1=0.6, p2=0.9, execution_succeeded=True)
    assert trace["score"] == round(0.3 * 0.6 + 0.4 * 0.9 + 0.3 * 1.0, 2)
    assert trace["label"] == "high"
    assert trace["weights"] == {"p1": 0.3, "p2": 0.4, "e": 0.3}
    assert trace["review_skipped"] is False


def test_confidence_failed_execution_sets_e_to_zero():
    trace = compute_confidence(p1=0.9, execution_succeeded=False, review_skipped=True)
    assert trace["e"] == 0.0
    assert trace["score"] == 0.63


@pytest.mark.parametrize(
    "score,expected_label",
    [
        (0.95, "high"),
        (0.75, "high"),
        (0.74, "medium"),
        (0.50, "medium"),
        (0.49, "low"),
        (0.0, "low"),
    ],
)
def test_confidence_labels(score, expected_label):
    assert confidence_label(score) == expected_label


# ---------------------------------------------------------------------------
# Veto-only sqlglot gate
# ---------------------------------------------------------------------------

_GATE_SCHEMA = {
    "tables": {
        "books": {"columns": [{"name": "id"}, {"name": "title"}]},
        "orders": {"columns": [{"name": "id"}, {"name": "book_id"}]},
    }
}


def test_static_gate_accepts_known_identifiers_and_skips_review():
    outcome = static_validate("SELECT title FROM books", _GATE_SCHEMA)
    assert outcome["ok"] is True
    assert outcome["is_simple_read"] is True
    assert should_skip_pass2("SELECT title FROM books", outcome, 0.9) is True
    assert should_skip_pass2("SELECT title FROM books", outcome, 0.89) is False


def test_static_gate_vetoes_unknown_table():
    outcome = static_validate("SELECT id FROM missing_table", _GATE_SCHEMA)
    assert outcome["ok"] is False
    assert any("missing_table" in reason for reason in outcome["veto_reasons"])
    assert should_skip_pass2("SELECT id FROM missing_table", outcome, 0.99) is False


def test_static_gate_vetoes_unknown_column():
    outcome = static_validate("SELECT nope FROM books", _GATE_SCHEMA)
    assert outcome["ok"] is False
    assert any("nope" in reason for reason in outcome["veto_reasons"])


def test_static_gate_requires_review_for_aggregate_and_join():
    aggregate = static_validate("SELECT count(*) FROM books", _GATE_SCHEMA)
    assert aggregate["ok"] is True
    assert aggregate["is_simple_read"] is False
    assert should_skip_pass2("SELECT count(*) FROM books", aggregate, 0.99) is False

    joined = static_validate(
        "SELECT b.title, o.id FROM books b JOIN orders o ON o.book_id = b.id",
        _GATE_SCHEMA,
    )
    assert joined["ok"] is True
    assert joined["is_simple_read"] is False


# ---------------------------------------------------------------------------
# Deterministic chart selector
# ---------------------------------------------------------------------------


def test_chart_selector_line_for_date_and_numeric():
    spec = select_chart(
        ["month", "revenue"],
        [["2024-01-01", 10], ["2024-02-01", 20]],
    )
    assert spec is not None
    assert spec["type"] == "line"
    assert spec["x_key"] == "month"
    assert spec["y_keys"] == ["revenue"]


def test_chart_selector_bar_for_category_and_numeric():
    spec = select_chart(["region", "sales"], [["north", 10], ["south", 12]])
    assert spec is not None
    assert spec["type"] == "bar"
    assert spec["x_key"] == "region"
    assert spec["y_keys"] == ["sales"]


def test_chart_selector_scatter_for_two_numeric_columns():
    spec = select_chart(["price", "quantity"], [[1.5, 3], [2.0, 5]])
    assert spec is not None
    assert spec["type"] == "scatter"
    assert spec["x_key"] == "price"
    assert spec["y_keys"] == ["quantity"]


def test_chart_selector_returns_none_for_single_aggregate_row():
    assert select_chart(["total"], [[42]]) is None


def test_chart_selector_marks_bar_truncated_above_20_categories():
    rows = [[f"category-{index}", index] for index in range(25)]
    spec = select_chart(["category", "value"], rows)
    assert spec is not None
    assert spec["type"] == "bar"
    assert spec["truncated"] is True


# ---------------------------------------------------------------------------
# QueryService two-pass wiring
# ---------------------------------------------------------------------------


def _patch_query_dependencies(monkeypatch, schema):
    fake_db = object()
    fake_schema_service = MagicMock()
    fake_schema_service.get_schema.return_value = schema
    monkeypatch.setattr(query_service_module, "get_database", lambda: fake_db)
    monkeypatch.setattr(query_service_module, "SchemaService", lambda db: fake_schema_service)
    return fake_db


class _StructuredLLM:
    def __init__(self, sql, p1=0.95, p2=0.6):
        self.sql = sql
        self.p1 = p1
        self.p2 = p2
        self.critique_calls = 0

    def generate_sql_candidate(self, question, schema, conversation_context=None):
        return {
            "sql": self.sql,
            "explanation": "structured test candidate",
            "confidence_p1": self.p1,
            "structured": True,
        }

    def critique_sql(self, question, sql, schema, conversation_context=None):
        self.critique_calls += 1
        return {"sql": sql, "confidence_p2": self.p2, "issues": [], "revised": False}

    def generate_sql(self, question, schema, conversation_context=None):
        raise AssertionError("legacy generation should not run for structured candidates")

    def generate_answer(self, question, sql, result_preview):
        return "One book."


def test_query_service_skips_pass2_for_clean_simple_read(monkeypatch):
    _patch_query_dependencies(
        monkeypatch,
        {"tables": {"books": {"columns": [{"name": "id"}, {"name": "title"}]}}},
    )
    llm = _StructuredLLM(sql="SELECT id FROM books", p1=0.95)
    mock_exec = MagicMock()
    mock_exec.execute.return_value = {
        "columns": ["id"],
        "rows": [[1]],
        "row_count": 1,
        "truncated": False,
        "execution_time_ms": 1.0,
    }

    service = QueryService(
        llm_service=llm,
        sql_safety_service=SQLSafetyService(),
        sql_execution_service=mock_exec,
    )
    response = service.process_question("Show ids from books")

    assert llm.critique_calls == 0
    assert response["route"] == "simple_query"
    assert response["selected_tables"] == ["books"]
    assert response["confidence_trace"]["review_skipped"] is True
    assert response["confidence"] == compute_confidence(
        p1=0.95, execution_succeeded=True, review_skipped=True
    )["score"]


def test_query_service_triggers_pass2_when_static_gate_vetoes(monkeypatch):
    _patch_query_dependencies(
        monkeypatch,
        {"tables": {"books": {"columns": [{"name": "id"}, {"name": "title"}]}}},
    )
    llm = _StructuredLLM(sql="SELECT missing_col FROM books", p1=0.95, p2=0.5)
    mock_exec = MagicMock()
    mock_exec.execute.return_value = {
        "columns": ["missing_col"],
        "rows": [[1]],
        "row_count": 1,
        "truncated": False,
        "execution_time_ms": 1.0,
    }

    service = QueryService(
        llm_service=llm,
        sql_safety_service=SQLSafetyService(),
        sql_execution_service=mock_exec,
    )
    response = service.process_question("Show ids from books")

    assert llm.critique_calls == 1
    trace = response["confidence_trace"]
    assert trace["review_skipped"] is False
    assert trace["p2"] == 0.5
    assert trace["veto_reasons"]
    assert response["confidence"] == compute_confidence(
        p1=0.95, p2=0.5, execution_succeeded=True, review_skipped=False
    )["score"]


def test_query_service_populates_chart_spec(monkeypatch):
    _patch_query_dependencies(
        monkeypatch,
        {"tables": {"sales": {"columns": [{"name": "region"}, {"name": "amount"}]}}},
    )
    llm = _StructuredLLM(sql="SELECT region, amount FROM sales", p1=0.95)
    mock_exec = MagicMock()
    mock_exec.execute.return_value = {
        "columns": ["region", "amount"],
        "rows": [["north", 10], ["south", 12]],
        "row_count": 2,
        "truncated": False,
        "execution_time_ms": 1.0,
    }

    service = QueryService(
        llm_service=llm,
        sql_safety_service=SQLSafetyService(),
        sql_execution_service=mock_exec,
    )
    response = service.process_question("Show region amounts from sales")

    assert response["chart_spec"]["type"] == "bar"
    assert response["chart_spec"]["x_key"] == "region"
    assert response["confidence_label"] == "high"


def test_repair_aborts_when_repaired_sql_repeats_a_previous_attempt(monkeypatch):
    _patch_query_dependencies(
        monkeypatch,
        {"tables": {"books": {"columns": [{"name": "id"}]}}},
    )
    llm = MagicMock()
    llm.generate_sql.return_value = "SELECT bad FROM books"
    llm.fix_sql.return_value = "SELECT bad FROM books"
    mock_exec = MagicMock()
    mock_exec.execute.side_effect = SQLExecutionError("column bad does not exist")

    service = QueryService(
        llm_service=llm,
        sql_safety_service=SQLSafetyService(),
        sql_execution_service=mock_exec,
        max_sql_retries=2,
    )
    response = service.process_question("Show books")

    assert response["retries_used"] == 0
    assert mock_exec.execute.call_count == 1


def test_repair_aborts_read_to_auto_executable_write(monkeypatch):
    _patch_query_dependencies(
        monkeypatch,
        {"tables": {"books": {"columns": [{"name": "id"}]}}},
    )
    llm = MagicMock()
    llm.generate_sql.return_value = "SELECT bad FROM books"
    llm.fix_sql.return_value = "INSERT INTO books (id) VALUES (1)"
    mock_exec = MagicMock()
    mock_exec.execute.side_effect = SQLExecutionError("column bad does not exist")

    service = QueryService(
        llm_service=llm,
        sql_safety_service=SQLSafetyService(),
        sql_execution_service=mock_exec,
        max_sql_retries=2,
    )
    response = service.process_question("Show books")

    assert response["retries_used"] == 0
    assert mock_exec.execute.call_count == 1
