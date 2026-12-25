"""Veto-only static SQL validation against the connected schema.

This module never blocks execution. It only flags unknown identifiers or
syntax problems so the query pipeline can trigger a Pass 2 self-critique.
"""

from typing import Any

import sqlglot
from sqlglot import exp

DIALECT = "postgres"
MAX_SIMPLE_READ_CHARS = 280

_AGGREGATE_NODES = (exp.Count, exp.Sum, exp.Avg, exp.Min, exp.Max)


def _normalize(name: Any) -> str:
    return str(name or "").strip().strip('"').lower()


def _schema_tables(schema: Any) -> dict[str, Any]:
    tables = schema.get("tables") if isinstance(schema, dict) else None
    return tables if isinstance(tables, dict) else {}


def _table_columns(table_info: Any) -> set[str]:
    columns: set[str] = set()
    if not isinstance(table_info, dict):
        return columns

    for column in table_info.get("columns", []) or []:
        name = column.get("name") if isinstance(column, dict) else column
        if name:
            columns.add(_normalize(name))

    for pk in table_info.get("primary_keys", []) or []:
        columns.add(_normalize(pk))

    for fk in table_info.get("foreign_keys", []) or []:
        if isinstance(fk, dict):
            if fk.get("column"):
                columns.add(_normalize(fk["column"]))
            if fk.get("references_column"):
                columns.add(_normalize(fk["references_column"]))
    return columns


def static_validate(sql: str, schema: Any) -> dict[str, Any]:
    """Parse SQL with sqlglot and check identifiers against the schema.

    Returns `{ok, veto_reasons, tables, is_read, is_simple_read, parse_error}`.
    """
    outcome: dict[str, Any] = {
        "ok": True,
        "veto_reasons": [],
        "tables": [],
        "is_read": False,
        "is_simple_read": False,
        "parse_error": None,
    }

    if not sql or not str(sql).strip():
        outcome.update(ok=False, veto_reasons=["SQL is empty."])
        return outcome

    try:
        statements = [s for s in sqlglot.parse(sql, read=DIALECT) if s is not None]
    except Exception as exc:
        outcome.update(
            ok=False,
            parse_error=str(exc),
            veto_reasons=[f"SQL could not be parsed: {exc}"],
        )
        return outcome

    if len(statements) != 1:
        outcome.update(ok=False, veto_reasons=["Exactly one SQL statement is required."])
        return outcome

    root = statements[0]
    cte_names = {_normalize(cte.alias_or_name) for cte in root.find_all(exp.CTE)}
    subquery_aliases = {
        _normalize(subquery.alias)
        for subquery in root.find_all(exp.Subquery)
        if subquery.alias
    }

    tables = _schema_tables(schema)
    schema_index = {_normalize(name): info for name, info in tables.items()}

    alias_map: dict[str, str] = {}
    referenced: list[str] = []
    for node in root.find_all(exp.Table):
        name = _normalize(node.name)
        if not name or name in cte_names:
            continue
        referenced.append(name)
        alias = _normalize(node.alias) or name
        alias_map[alias] = name
    referenced = list(dict.fromkeys(referenced))
    outcome["tables"] = referenced

    veto_reasons: list[str] = []
    # HITL-gated DDL/DML may legitimately target brand-new tables/columns that
    # cannot exist in the connected schema yet; only vet identifiers on reads.
    is_mutation = isinstance(
        root, (exp.Create, exp.Alter, exp.Insert, exp.Update, exp.Delete)
    )
    if not is_mutation:
        for name in referenced:
            if name not in schema_index:
                veto_reasons.append(
                    f"Unknown table '{name}' is not in the connected schema."
                )

        available = {
            name: _table_columns(schema_index[name])
            for name in referenced
            if name in schema_index
        }
        all_available = set().union(*available.values()) if available else set()
        select_aliases = {
            _normalize(alias.alias) for alias in root.find_all(exp.Alias) if alias.alias
        }
        wildcard_scopes = cte_names | subquery_aliases

        for column in root.find_all(exp.Column):
            name = _normalize(column.name)
            if not name or name == "*":
                continue
            qualifier = _normalize(column.table)

            if qualifier:
                if qualifier in wildcard_scopes:
                    continue
                target = alias_map.get(qualifier, qualifier)
                if target not in available:
                    if target not in schema_index:
                        veto_reasons.append(
                            f"Unknown table '{target}' referenced by column '{qualifier}.{name}'."
                        )
                    continue
                if name not in available[target]:
                    veto_reasons.append(
                        f"Unknown column '{target}.{name}' is not in the connected schema."
                    )
            else:
                if name in select_aliases:
                    continue
                if name not in all_available:
                    veto_reasons.append(
                        f"Unknown column '{name}' is not in the connected schema."
                    )

    outcome["veto_reasons"] = list(dict.fromkeys(veto_reasons))
    outcome["ok"] = not veto_reasons

    is_read = isinstance(root, (exp.Select, exp.Union))
    outcome["is_read"] = is_read
    outcome["is_simple_read"] = bool(
        is_read
        and isinstance(root, exp.Select)
        and len(sql) <= MAX_SIMPLE_READ_CHARS
        and not root.find(exp.Join)
        and not root.find(exp.Subquery)
        and not root.find(exp.With)
        and not root.find(exp.Group)
        and not any(isinstance(node, exp.Union) for node in root.walk())
        and not any(root.find(node) for node in _AGGREGATE_NODES)
    )
    return outcome


def should_skip_pass2(sql: str, static_result: dict[str, Any], p1: Any) -> bool:
    """Skip self-critique only for a clean, simple read with high Pass 1 confidence."""
    try:
        confidence = float(p1)
    except (TypeError, ValueError):
        return False
    return bool(
        static_result.get("ok")
        and static_result.get("is_simple_read")
        and confidence >= 0.9
    )


def extract_table_names(sql: str) -> list[str]:
    """Return referenced table names from SQL, best-effort and CTE-aware."""
    try:
        root = sqlglot.parse_one(sql, read=DIALECT)
    except Exception:
        return []
    cte_names = {_normalize(cte.alias_or_name) for cte in root.find_all(exp.CTE)}
    names = [
        _normalize(table.name)
        for table in root.find_all(exp.Table)
        if _normalize(table.name) and _normalize(table.name) not in cte_names
    ]
    return list(dict.fromkeys(names))


def statement_kind(sql: str) -> str:
    """Classify SQL as `read`, `write`, `other`, or `unknown`."""
    try:
        root = sqlglot.parse_one(sql, read=DIALECT)
    except Exception:
        return "unknown"
    if isinstance(root, (exp.Select, exp.Union)):
        return "read"
    if isinstance(root, (exp.Insert, exp.Update, exp.Delete)):
        return "write"
    return "other"
