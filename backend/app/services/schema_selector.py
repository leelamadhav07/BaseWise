"""Deterministic schema relevance selection and prompt budgeting.

Scores tables against normalized question/context keywords, keeps the top
matching tables, expands one hop across foreign keys, and prunes the rendered
schema to a character budget while preserving keys and date columns.
"""

import difflib
import re
from typing import Any, Callable, Optional

DEFAULT_TOP_TABLES = 3
DEFAULT_COMPLEX_TOP_TABLES = 5
DEFAULT_FALLBACK_FULL_SCHEMA_TABLES = 10
DEFAULT_FALLBACK_TOP_TABLES = 6
DEFAULT_SCHEMA_CHAR_BUDGET = 4000
DEFAULT_MAX_HISTORY_TURNS = 8

_COMPLEX_QUERY_RE = re.compile(
    r"\b(?:join|with|cte|over|partition\s+by|window|subquery|nested|union|intersect|except|"
    r"compare|comparison|cohort|funnel|retention|rank|dense_rank|row_number|lag|lead|across|between)\b",
    re.IGNORECASE,
)

_STOPWORDS = {
    "a", "about", "after", "again", "against", "all", "also", "an", "and", "any", "are",
    "as", "at", "be", "been", "before", "between", "both", "but", "by", "can", "column",
    "columns", "could", "count", "data", "database", "details", "did", "display", "do",
    "does", "each", "every", "fetch", "find", "first", "for", "from", "get", "give",
    "group", "had", "has", "have", "having", "help", "hi", "hello", "how", "in", "info",
    "information", "into", "is", "it", "its", "just", "last", "latest", "limit", "list",
    "many", "max", "me", "min", "much", "my", "new", "no", "not", "number", "of", "ok",
    "okay", "old", "on", "only", "or", "our", "over", "per", "please", "query",
    "recent", "record", "records", "return", "row", "rows", "run", "select", "show",
    "some", "sum", "table", "tables", "than", "that", "the", "their", "these", "they",
    "this", "those", "to", "top", "total", "under", "us", "value", "values", "was",
    "we", "were", "what", "when", "where", "which", "who", "why", "will", "with",
    "would", "yes", "you", "your",
}

_STRICT_INTERNAL_TABLES = {"refresh_tokens", "query_history", "oauth_accounts"}
_AUTH_SHARED_INTERNAL_TABLES = {"users"}

_SYNONYMS = {
    "revenue": {"sales", "amount", "total", "price", "income", "value"},
    "sales": {"revenue", "amount", "total", "order"},
    "customer": {"client", "buyer", "user"},
    "client": {"customer"},
    "user": {"account", "member", "customer"},
    "account": {"user"},
    "order": {"purchase", "sale", "transaction"},
    "purchase": {"order"},
    "employee": {"staff", "worker"},
    "staff": {"employee"},
    "money": {"amount", "price", "total", "cost"},
    "cost": {"price", "amount"},
    "price": {"cost", "amount"},
    "qty": {"quantity"},
    "quantity": {"qty"},
    "num": {"number", "no"},
    "phone": {"mobile", "telephone"},
    "mobile": {"phone"},
    "created": {"date", "timestamp", "time"},
    "date": {"created", "timestamp", "time", "day"},
    "daily": {"day", "date", "created", "timestamp"},
    "monthly": {"month", "date", "created", "timestamp"},
    "yearly": {"year", "date", "created", "timestamp"},
    "time": {"date", "timestamp", "created", "day"},
}

_DATE_TYPE_TOKENS = ("date", "time", "timestamp", "datetime", "period", "month", "year", "day")

IDENTIFIER_RE = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")


def _tokenize_identifier(name: Any) -> list[str]:
    spaced = re.sub(r"([a-z0-9])([A-Z])", r"\1 \2", str(name or ""))
    return [token.lower() for token in re.split(r"[^A-Za-z0-9]+", spaced) if token]


def _tokenize_text(text: str) -> list[str]:
    tokens: list[str] = []
    for raw in re.findall(r"[A-Za-z0-9_]+", (text or "").lower()):
        tokens.extend(part for part in raw.split("_") if part)
    return tokens


def _is_internal_app_table(table_name: str, table_info: Any) -> bool:
    """Return True for BaseWise internal app-state tables so they never hijack user queries."""
    lowered = str(table_name or "").lower()
    if lowered in _STRICT_INTERNAL_TABLES:
        return True
    if lowered in _AUTH_SHARED_INTERNAL_TABLES and isinstance(table_info, dict):
        col_names = {
            _column_name(col).lower()
            for col in (table_info.get("columns") or [])
        }
        return "hashed_password" in col_names
    return False


def _question_explicitly_names_table(question: str, table_name: str) -> bool:
    """Return True when the prompt directly mentions the full table identifier."""
    question_lower = (question or "").lower()
    name_lower = str(table_name or "").strip().lower()
    if not name_lower:
        return False
    if re.search(rf"(?<![a-z0-9_]){re.escape(name_lower)}(?![a-z0-9_])", question_lower):
        return True
    spaced_name = r"\s+".join(re.escape(part) for part in name_lower.split("_") if part)
    if spaced_name and spaced_name != re.escape(name_lower):
        return bool(
            re.search(rf"(?<![a-z0-9_]){spaced_name}(?![a-z0-9_])", question_lower)
        )
    return False


def _inflections(token: str) -> set[str]:
    variants = {token}
    if token.endswith("ies") and len(token) > 4:
        variants.add(token[:-3] + "y")
    elif token.endswith("ses") and len(token) > 4:
        variants.add(token[:-2])
    elif token.endswith("es") and len(token) > 3:
        variants.add(token[:-2])
        variants.add(token[:-1])
    elif token.endswith("s") and not token.endswith("ss") and len(token) > 3:
        variants.add(token[:-1])
    elif len(token) > 2 and not token.endswith("s"):
        variants.add(f"{token}s")
    if token.endswith("y") and len(token) > 3 and token[-2] not in "aeiou":
        variants.add(f"{token[:-1]}ies")
    return variants


def _keyword_variants(token: str) -> set[str]:
    variants: set[str] = set()
    for base in _inflections(token):
        variants.add(base)
        variants.update(_SYNONYMS.get(base, set()))
        variants.update(_inflections(base))
    return variants


def _column_name(column: Any) -> str:
    if isinstance(column, dict):
        return str(column.get("name") or "")
    return str(column or "")


def _column_type(column: Any) -> str:
    if isinstance(column, dict):
        return str(column.get("type") or "")
    return ""


def _column_count(table_info: Any) -> int:
    if not isinstance(table_info, dict):
        return 0
    columns = table_info.get("columns")
    return len(columns) if isinstance(columns, list) else 0


class SchemaSelector:
    """Select the most relevant tables and prune the schema prompt to a budget."""

    def __init__(
        self,
        top_tables: int = DEFAULT_TOP_TABLES,
        fallback_full_schema_tables: int = DEFAULT_FALLBACK_FULL_SCHEMA_TABLES,
        fallback_top_tables: int = DEFAULT_FALLBACK_TOP_TABLES,
        char_budget: int = DEFAULT_SCHEMA_CHAR_BUDGET,
        max_history_turns: int = DEFAULT_MAX_HISTORY_TURNS,
    ):
        self.top_tables = max(1, int(top_tables))
        self.fallback_full_schema_tables = max(0, int(fallback_full_schema_tables))
        self.fallback_top_tables = max(1, int(fallback_top_tables))
        self.char_budget = max(200, int(char_budget))
        self.max_history_turns = max(0, int(max_history_turns))

    def extract_keywords(
        self,
        question: str,
        conversation_context: Optional[list[dict[str, Any]]] = None,
    ) -> list[str]:
        texts = [question or ""]
        for turn in (conversation_context or [])[-self.max_history_turns :]:
            if isinstance(turn, dict):
                texts.append(str(turn.get("question") or ""))
                texts.append(str(turn.get("sql") or ""))

        keywords: list[str] = []
        seen: set[str] = set()
        for text in texts:
            for token in _tokenize_text(text):
                if len(token) < 2 or token in _STOPWORDS or token in seen:
                    continue
                seen.add(token)
                keywords.append(token)
        return keywords

    def _table_field_tokens(self, table_name: str, table_info: Any) -> set[str]:
        tokens = set(_tokenize_identifier(table_name))
        if not isinstance(table_info, dict):
            return tokens

        for column in table_info.get("columns", []) or []:
            tokens.update(_tokenize_identifier(_column_name(column)))

        for pk in table_info.get("primary_keys", []) or []:
            tokens.update(_tokenize_identifier(pk))

        foreign_keys = table_info.get("foreign_keys", []) or []
        for fk in foreign_keys:
            if not isinstance(fk, dict):
                continue
            tokens.update(_tokenize_identifier(fk.get("column")))
            tokens.update(_tokenize_identifier(fk.get("references_table")))
            tokens.update(_tokenize_identifier(fk.get("references_column")))

        for token in list(tokens):
            tokens.update(_inflections(token))
        return tokens

    def score_tables(
        self,
        tables: dict[str, Any],
        keywords: list[str],
    ) -> dict[str, int]:
        scores: dict[str, int] = {}
        for name, info in tables.items():
            fields = self._table_field_tokens(name, info)
            score = 0
            for keyword in keywords:
                if _keyword_variants(keyword) & fields:
                    score += 1
            scores[name] = score
        return scores

    def expand_foreign_keys(
        self,
        tables: dict[str, Any],
        selected: list[str],
        *,
        max_hops: int = 1,
    ) -> list[str]:
        selected_set = set(selected)
        frontier = list(selected)
        ordered_neighbors: list[str] = []

        for _ in range(max(1, int(max_hops))):
            next_hop: set[str] = set()
            for name in frontier:
                info = tables.get(name)
                if not isinstance(info, dict):
                    continue
                for fk in info.get("foreign_keys", []) or []:
                    if isinstance(fk, dict):
                        referenced = fk.get("references_table")
                        if referenced in tables and referenced not in selected_set:
                            next_hop.add(referenced)

                for other_name, other_info in tables.items():
                    if other_name in selected_set or not isinstance(other_info, dict):
                        continue
                    for fk in other_info.get("foreign_keys", []) or []:
                        if isinstance(fk, dict) and fk.get("references_table") == name:
                            next_hop.add(other_name)

            if not next_hop:
                break
            hop_list = [name for name in tables if name in next_hop]
            ordered_neighbors.extend(hop_list)
            selected_set.update(hop_list)
            frontier = hop_list

        return list(selected) + ordered_neighbors

    def _is_essential_column(
        self,
        column: Any,
        table_info: dict[str, Any],
    ) -> bool:
        name = _column_name(column).lower()
        if not name:
            return False
        if name == "id" or name.endswith("_id") or name.endswith("id"):
            return True
        if name in {str(pk).lower() for pk in table_info.get("primary_keys", []) or []}:
            return True
        fk_columns = {
            str(fk.get("column", "")).lower()
            for fk in table_info.get("foreign_keys", []) or []
            if isinstance(fk, dict)
        }
        fk_references = {
            str(fk.get("references_column", "")).lower()
            for fk in table_info.get("foreign_keys", []) or []
            if isinstance(fk, dict)
        }
        if name in fk_columns or name in fk_references:
            return True
        column_type = _column_type(column).lower()
        return any(token in column_type for token in _DATE_TYPE_TOKENS)

    def _apply_char_budget(
        self,
        tables: dict[str, Any],
        selected: list[str],
    ) -> tuple[dict[str, Any], bool]:
        working: dict[str, Any] = {}
        for name in selected:
            info = tables.get(name) if isinstance(tables.get(name), dict) else {}
            working[name] = {
                "columns": [
                    dict(column) if isinstance(column, dict) else {"name": str(column)}
                    for column in (info.get("columns") or [])
                ],
                "primary_keys": list(info.get("primary_keys") or []),
                "foreign_keys": [
                    dict(fk) for fk in (info.get("foreign_keys") or []) if isinstance(fk, dict)
                ],
            }

        def current_size() -> int:
            return len(str({"tables": working}))

        truncated = False
        while current_size() > self.char_budget:
            best_table: Optional[str] = None
            best_index: Optional[int] = None
            for name, info in working.items():
                droppable = [
                    idx
                    for idx, column in enumerate(info["columns"])
                    if not self._is_essential_column(column, info)
                ]
                if not droppable:
                    continue
                if best_table is None or len(info["columns"]) > len(working[best_table]["columns"]):
                    best_table = name
                    best_index = droppable[-1]

            if best_table is not None and best_index is not None:
                working[best_table]["columns"].pop(best_index)
                truncated = True
                continue

            if len(working) <= 1:
                break
            drop_name = max(
                working,
                key=lambda name: (len(working[name]["columns"]), name),
            )
            working.pop(drop_name)
            truncated = True

        return working, truncated

    def select(
        self,
        schema: Any,
        question: str,
        conversation_context: Optional[list[dict[str, Any]]] = None,
        row_counts: Optional[dict[str, int]] = None,
        row_count_provider: Optional[Callable[[], Optional[dict[str, int]]]] = None,
    ) -> dict[str, Any]:
        tables = schema.get("tables") if isinstance(schema, dict) else None
        if not isinstance(tables, dict):
            tables = {}

        keywords = self.extract_keywords(question, conversation_context)
        candidate_tables = {
            name: info
            for name, info in tables.items()
            if not _is_internal_app_table(name, info)
            or _question_explicitly_names_table(question, name)
        }

        scores = self.score_tables(candidate_tables, keywords)
        # Keep pure overlap scoring; break ties in favor of direct table-name matches.
        table_name_hits: dict[str, int] = {}
        for name in candidate_tables:
            name_tokens: set[str] = set()
            for part in _tokenize_identifier(name):
                name_tokens.update(_inflections(part))
            table_name_hits[name] = (
                1 if any(_keyword_variants(kw) & name_tokens for kw in keywords) else 0
            )

        positive_matches = [name for name in candidate_tables if scores.get(name, 0) > 0]
        is_complex = (
            bool(_COMPLEX_QUERY_RE.search(question or ""))
            or len((question or "").split()) >= 16
        )
        effective_top = (
            max(self.top_tables, DEFAULT_COMPLEX_TOP_TABLES) if is_complex else self.top_tables
        )
        effective_hops = 2 if is_complex else 1

        matched = sorted(
            positive_matches,
            key=lambda name: (-scores[name], -table_name_hits.get(name, 0), name),
        )[:effective_top]

        if matched:
            selected = self.expand_foreign_keys(candidate_tables, matched, max_hops=effective_hops)
        elif len(candidate_tables) <= self.fallback_full_schema_tables:
            selected = list(candidate_tables)
        else:
            counts = row_counts
            if counts is None and row_count_provider is not None:
                try:
                    counts = row_count_provider()
                except Exception:
                    counts = None
            if not isinstance(counts, dict):
                counts = {}
            selected = sorted(
                candidate_tables,
                key=lambda name: (
                    -int(counts.get(name, 0) or 0),
                    -_column_count(candidate_tables.get(name)),
                    name,
                ),
            )[: self.fallback_top_tables]

        pruned, truncated = self._apply_char_budget(candidate_tables, selected)

        return {
            "schema": {"tables": pruned},
            "selected_tables": list(pruned.keys()),
            "seed_tables": list(matched),
            "keywords": keywords,
            "scores": scores,
            "truncated": truncated,
        }


def select_schema(
    schema: Any,
    question: str,
    conversation_context: Optional[list[dict[str, Any]]] = None,
    row_counts: Optional[dict[str, int]] = None,
) -> dict[str, Any]:
    """Convenience wrapper returning the pruned schema dict."""
    return SchemaSelector().select(
        schema,
        question,
        conversation_context=conversation_context,
        row_counts=row_counts,
    )["schema"]


def select_tables(
    schema: Any,
    question: str,
    conversation_context: Optional[list[dict[str, Any]]] = None,
    row_counts: Optional[dict[str, int]] = None,
) -> list[str]:
    """Convenience wrapper returning the selected table names."""
    return SchemaSelector().select(
        schema,
        question,
        conversation_context=conversation_context,
        row_counts=row_counts,
    )["selected_tables"]


def _collect_schema_names(schema: Any) -> tuple[dict[str, str], dict[str, str]]:
    """Return (tables {lower: original}, columns {lower: original}) for real user tables.

    Internal BaseWise auth tables are excluded from the correction candidate pool
    so misspellings are never "corrected" into internal tables unless explicitly named.
    """
    tables: dict[str, str] = {}
    columns: dict[str, str] = {}
    schema_tables = schema.get("tables") if isinstance(schema, dict) else None
    if not isinstance(schema_tables, dict):
        return tables, columns
    for name, info in schema_tables.items():
        if _is_internal_app_table(name, info):
            continue
        tables[str(name).lower()] = str(name)
        if isinstance(info, dict):
            for column in info.get("columns", []) or []:
                col_name = _column_name(column)
                if col_name:
                    columns[col_name.lower()] = col_name
    return tables, columns


def correct_identifiers(
    question: str,
    schema: Any,
    *,
    threshold: float = 0.72,
) -> dict[str, Any]:
    """Fuzzy-correct misspelled table/column mentions against the live schema.

    Returns ``{corrected_question, corrections}`` where each correction is
    ``{original, corrected, type}``. Only tokens above ``threshold`` similarity
    to a real schema name are corrected. Never invents identifiers absent from
    the schema.
    """
    tables, columns = _collect_schema_names(schema)
    all_names = {**tables, **columns}
    name_types = {name: "table" for name in tables}
    name_types.update({name: "column" for name in columns})

    tokens = IDENTIFIER_RE.findall(question or "")
    corrections: list[dict[str, str]] = []
    corrected = question

    for token in tokens:
        low = token.lower()
        if low in all_names or low in _STOPWORDS or len(low) < 3:
            continue
        candidates = list(all_names.keys())
        matches = difflib.get_close_matches(low, candidates, n=1, cutoff=threshold)
        if not matches:
            continue
        match = matches[0]
        pattern = rf"(?<![A-Za-z0-9_]){re.escape(token)}(?![A-Za-z0-9_])"
        if not re.search(pattern, corrected):
            continue
        corrected = re.sub(pattern, match, corrected)
        corrections.append(
            {"original": token, "corrected": match, "type": name_types.get(match, "column")}
        )

    return {"corrected_question": corrected, "corrections": corrections}
