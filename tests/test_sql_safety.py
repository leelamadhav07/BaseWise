import pytest
from app.services.sql_safety_service import SQLSafetyService


@pytest.fixture
def safety_service():
    return SQLSafetyService()


def test_safety_allows_valid_select(safety_service):
    is_safe, msg = safety_service.validate("SELECT * FROM customers;")
    assert is_safe is True
    assert "safe" in msg.lower() or "passed" in msg.lower()

    assessment = safety_service.assess_risk("SELECT * FROM customers;")
    assert assessment["safe"] is True
    assert assessment["operation"] == "SELECT"
    assert 0 <= assessment["risk_score"] <= 10
    assert assessment["risk_score"] == 5
    assert assessment["risk_level"] == "low"


def test_safety_allows_select_with_where_and_order(safety_service):
    is_safe, _ = safety_service.validate("SELECT id, name FROM customers WHERE city = 'Delhi' ORDER BY id ASC")
    assert is_safe is True


def test_safety_allows_union_select(safety_service):
    assessment = safety_service.assess_risk("SELECT id FROM customers UNION SELECT id FROM orders")
    assert assessment["safe"] is True
    assert assessment["risk_score"] == 5
    assert assessment["risk_level"] == "low"


def test_safety_rejects_empty(safety_service):
    for raw in ("", "   \n\t  "):
        assessment = safety_service.assess_risk(raw)
        assert assessment["safe"] is False
        assert assessment["risk_score"] == 100
        assert assessment["risk_level"] == "blocked"
        assert "empty" in assessment["message"].lower()


@pytest.mark.parametrize(
    "sql",
    [
        "GRANT ALL PRIVILEGES ON customers TO public;",
        "REVOKE ALL ON customers FROM public;",
        "COPY customers TO '/tmp/out.csv';",
        "EXECUTE my_prepared_stmt;",
        "CREATE FUNCTION hack() RETURNS INT AS 'SELECT 1' LANGUAGE SQL;",
        "ALTER DATABASE postgres SET log_statement = 'none';",
        "TRUNCATE TABLE customers;",
    ],
)
def test_safety_blocks_ddl_privileges_and_commands(safety_service, sql):
    assessment = safety_service.assess_risk(sql)
    assert assessment["safe"] is False
    assert assessment["risk_score"] == 100
    assert assessment["risk_level"] == "blocked"


def test_safety_allows_drop_table_user_table_high_risk_hitl(safety_service):
    assessment = safety_service.assess_risk("DROP TABLE company_details;")
    assert assessment["safe"] is True
    assert assessment["operation"] == "DROP"
    assert assessment["risk_score"] == 95
    assert assessment["risk_level"] == "high"
    assert "never auto-executed" in " ".join(assessment["risk_reasons"]).lower()


def test_safety_blocks_drop_internal_tables(safety_service):
    for sql in (
        "DROP TABLE users;",
        "DROP TABLE refresh_tokens;",
        "DROP TABLE query_history;",
    ):
        assessment = safety_service.assess_risk(sql)
        assert assessment["safe"] is False, sql
        assert assessment["risk_level"] == "blocked", sql
        assert "internal" in assessment["message"].lower(), sql


def test_safety_blocks_drop_internal_table_without_schema(safety_service):
    # Internal-table protection must hold even when no schema context is supplied.
    assessment = safety_service.assess_risk("DROP TABLE users;")
    assert assessment["safe"] is False
    assert assessment["risk_level"] == "blocked"


def test_safety_routes_create_and_alter_table_to_high_risk_hitl(safety_service):
    create_res = safety_service.assess_risk("CREATE TABLE notes (id INT PRIMARY KEY, body TEXT);")
    assert create_res["safe"] is True
    assert create_res["operation"] == "CREATE"
    assert 80 <= create_res["risk_score"] <= 95
    assert create_res["risk_level"] == "high"

    alter_res = safety_service.assess_risk("ALTER TABLE customers ADD COLUMN tier TEXT;")
    assert alter_res["safe"] is True
    assert alter_res["operation"] == "ALTER"
    assert 80 <= alter_res["risk_score"] <= 95
    assert alter_res["risk_level"] == "high"


def test_safety_allows_insert_values_and_insert_select_risk_scores(safety_service):
    insert_values = safety_service.assess_risk(
        "INSERT INTO customers (name) VALUES ('Alice') RETURNING *;"
    )
    assert insert_values["safe"] is True
    assert insert_values["operation"] == "INSERT"
    assert insert_values["risk_score"] == 25
    assert insert_values["risk_level"] == "low"

    insert_select = safety_service.assess_risk(
        "INSERT INTO archive_customers SELECT * FROM customers;"
    )
    assert insert_select["safe"] is True
    assert insert_select["operation"] == "INSERT"
    assert insert_select["risk_score"] == 55
    assert insert_select["risk_level"] == "medium"


def test_safety_allows_insert_with_forbidden_word_inside_string_literal(safety_service):
    assessment = safety_service.assess_risk(
        "INSERT INTO logs (message) VALUES ('User asked to DROP item');"
    )
    assert assessment["safe"] is True
    assert assessment["risk_score"] == 25


def test_safety_scores_scoped_update_variants(safety_service):
    eq_single = safety_service.assess_risk(
        "UPDATE customers SET name = 'Bob' WHERE id = 1 RETURNING *;"
    )
    assert eq_single["safe"] is True
    assert eq_single["operation"] == "UPDATE"
    assert eq_single["risk_score"] == 50
    assert eq_single["risk_level"] == "medium"

    non_eq = safety_service.assess_risk(
        "UPDATE customers SET name = 'Bob' WHERE created_at > '2026-01-01';"
    )
    assert non_eq["safe"] is True
    assert non_eq["risk_score"] == 65
    assert non_eq["risk_level"] == "medium"

    multi_col = safety_service.assess_risk(
        "UPDATE customers SET name = 'Bob', city = 'Mumbai' WHERE id = 1;"
    )
    assert multi_col["safe"] is True
    assert multi_col["risk_score"] == 65
    assert multi_col["risk_level"] == "medium"


def test_safety_scores_scoped_delete(safety_service):
    assessment = safety_service.assess_risk("DELETE FROM customers WHERE id = 1;")
    assert assessment["safe"] is True
    assert assessment["operation"] == "DELETE"
    assert assessment["risk_score"] == 75
    assert assessment["risk_level"] == "high"


@pytest.mark.parametrize(
    "sql",
    [
        "UPDATE customers SET name = 'Hacked';",
        "DELETE FROM customers;",
        "UPDATE customers SET name = 'Hacked' WHERE 1 = 1;",
        "DELETE FROM customers WHERE 1=1;",
        "UPDATE customers SET name = 'Hacked' WHERE TRUE;",
        "DELETE FROM customers WHERE TRUE;",
        "DELETE FROM customers WHERE 'a' = 'a';",
        "UPDATE customers SET name = 'Hacked' WHERE id = 1 OR 1 = 1;",
        "DELETE FROM customers WHERE NOT FALSE;",
    ],
)
def test_safety_blocks_unscoped_or_tautological_dml(safety_service, sql):
    assessment = safety_service.assess_risk(sql)
    assert assessment["safe"] is False
    assert assessment["risk_score"] == 100
    assert assessment["risk_level"] == "blocked"


@pytest.mark.parametrize(
    "sql",
    [
        "INSERT INTO pg_catalog.pg_class (relname) VALUES ('hack');",
        "UPDATE information_schema.tables SET table_name = 'x' WHERE table_schema = 'public';",
        "DELETE FROM pg_catalog.pg_tables WHERE tablename = 'books';",
    ],
)
def test_safety_blocks_system_schema_writes(safety_service, sql):
    assessment = safety_service.assess_risk(sql)
    assert assessment["safe"] is False
    assert assessment["risk_score"] == 100
    assert assessment["risk_level"] == "blocked"
    assert "system schema" in assessment["message"].lower()


def test_safety_rejects_multiple_statements(safety_service):
    assessment = safety_service.assess_risk("SELECT * FROM customers; DROP TABLE customers;")
    assert assessment["safe"] is False
    assert assessment["risk_score"] == 100
    assert assessment["risk_level"] == "blocked"
    assert "multiple" in assessment["message"].lower()


def test_safety_rejects_sql_comments(safety_service):
    is_safe, msg = safety_service.validate("SELECT * FROM customers -- inline comment")
    assert is_safe is False
    assert "comment" in msg.lower()

    is_safe, msg = safety_service.validate("SELECT /* block comment */ * FROM customers")
    assert is_safe is False
    assert "comment" in msg.lower()


def test_safety_rejects_nested_cte_dml(safety_service):
    assessment = safety_service.assess_risk(
        "WITH deleted AS (DELETE FROM customers RETURNING *) SELECT * FROM deleted"
    )
    assert assessment["safe"] is False
    assert assessment["risk_score"] == 100
    assert assessment["risk_level"] == "blocked"


def test_safety_rejects_select_into(safety_service):
    assessment = safety_service.assess_risk("SELECT * INTO new_table FROM customers")
    assert assessment["safe"] is False
    assert assessment["risk_score"] == 100
    assert assessment["risk_level"] == "blocked"
