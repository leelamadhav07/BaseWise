"""Database-scoped conversational assistant for BaseWise.

Answers greetings/help and schema questions using ONLY the connected
database's cached schema metadata, and politely refuses off-topic prompts.
No SQL is executed from this module.
"""

import re
from typing import Any, Optional

from app.services.llm_service import _is_conversational_filler
from app.services.schema_selector import _inflections, _is_internal_app_table, _tokenize_identifier

KIND_GREETING = "greeting"
KIND_SCHEMA_QA = "schema_qa"
KIND_OFF_TOPIC = "off_topic"

MAX_OVERVIEW_TABLES = 12
MAX_EXAMPLES = 3

_ACK_PATTERN = re.compile(
    r"^(?:ok(?:ay)?(?:\s+got\s+it)?|got\s+it|cool|nice|great|perfect|sure|yes|no|yep|nope|"
    r"thanks|thank\s+you|thx|i\s+see|makes\s+sense|sounds\s+good|alright|fine)[\s!.]*$",
    re.IGNORECASE,
)

_HELP_PATTERN = re.compile(
    r"\b(?:help|what\s+can\s+you\s+do|capabilities|how\s+do\s+i\s+use|what\s+do\s+you\s+do)\b",
    re.IGNORECASE,
)

_SCHEMA_QUESTION_PATTERN = re.compile(
    r"\b(?:tables?|columns?|schema|fields?|keys?|relationships?|linked|related|connected)\b",
    re.IGNORECASE,
)

_CONCEPT_SYNONYMS = {
    "revenue": {"revenue", "amount", "price", "total", "sales", "cost", "income", "value"},
    "sales": {"sales", "revenue", "amount", "total", "order"},
    "date": {"date", "created", "updated", "timestamp", "time"},
    "user": {"user", "customer", "client", "account"},
    "customer": {"customer", "client", "user", "account"},
    "price": {"price", "amount", "cost", "total"},
}

_STOPWORDS = {
    "a", "an", "the", "for", "to", "of", "in", "on", "by", "with", "and", "or", "is",
    "are", "do", "does", "we", "i", "you", "my", "our", "should", "use", "using",
    "column", "columns", "field", "fields", "table", "tables", "what", "which",
    "how", "can", "could", "would", "please", "me", "give", "show", "list",
}


def _tables(schema: Any) -> dict[str, Any]:
    tables = schema.get("tables") if isinstance(schema, dict) else None
    if not isinstance(tables, dict):
        return {}
    return {
        name: info for name, info in tables.items() if not _is_internal_app_table(name, info)
    }


def _normalize(text: str) -> str:
    cleaned = re.sub(r"[^\w\s]", " ", (text or "").strip().lower())
    return re.sub(r"\s+", " ", cleaned)


def _words(text: str) -> list[str]:
    return [token for token in re.findall(r"[a-z0-9_]+", text) if token]


def _column_name(column: Any) -> str:
    if isinstance(column, dict):
        return str(column.get("name") or "")
    return str(column or "")


def _column_type(column: Any) -> str:
    if isinstance(column, dict):
        return str(column.get("type") or "")
    return ""


class DatabaseChatAssistant:
    """Deterministic, schema-grounded replies for non-SQL prompts."""

    def __init__(self, max_examples: int = MAX_EXAMPLES):
        self.max_examples = max(1, int(max_examples))

    def respond(self, question: str, schema: Any) -> dict[str, Any]:
        tables = _tables(schema)
        normalized = _normalize(question)

        if self._looks_like_schema_question(normalized):
            return self._result(
                KIND_SCHEMA_QA,
                self._answer_schema_question(normalized, tables),
                tables,
            )

        if _is_conversational_filler(question) or _ACK_PATTERN.match(normalized) or _HELP_PATTERN.search(normalized):
            return self._result(KIND_GREETING, self._greeting_message(tables), tables)

        return self._result(KIND_OFF_TOPIC, self.off_topic_message(), tables)

    def off_topic_message(self) -> str:
        return (
            "I'm scoped to your connected database, so I can't help with that. "
            "Ask me about your tables, columns, or relationships, or a data question I can turn into SQL."
        )

    def _result(self, kind: str, message: str, tables: dict[str, Any]) -> dict[str, Any]:
        return {
            "kind": kind,
            "message": message,
            "suggestions": self._example_questions(list(tables)),
            "table_count": len(tables),
        }

    def _looks_like_schema_question(self, normalized: str) -> bool:
        return bool(_SCHEMA_QUESTION_PATTERN.search(normalized)) and not _HELP_PATTERN.search(
            normalized
        )

    def _example_questions(self, table_names: list[str]) -> list[str]:
        examples: list[str] = []
        if table_names:
            first = table_names[0]
            examples.append(f"Show the first 10 rows from {first}")
            examples.append(f"How many rows are in {first}?")
            if len(table_names) > 1:
                examples.append(f"Explain the {table_names[1]} table")
            else:
                examples.append(f"What columns does {first} have?")
        examples.extend(
            [
                "What tables are in this database?",
                "How are my tables linked together?",
                "Which columns look like dates?",
            ]
        )
        unique: list[str] = []
        for example in examples:
            if example not in unique:
                unique.append(example)
        return unique[: self.max_examples]

    def _greeting_message(self, tables: dict[str, Any]) -> str:
        if tables:
            count = len(tables)
            intro = (
                f"Hi! I'm BaseWise, scoped to your connected database "
                f"({count} table{'s' if count != 1 else ''}). I can explain your schema, "
                "map table relationships, and turn plain-English data questions into guarded SQL."
            )
        else:
            intro = (
                "Hi! I'm BaseWise, your database-scoped assistant. I can explain a connected "
                "PostgreSQL schema, map relationships, and generate guarded SQL once tables are available."
            )
        examples = self._example_questions(list(tables))
        lines = "\n".join(f"- {example}" for example in examples)
        return f"{intro}\n\nTry asking:\n{lines}"

    def _mentioned_tables(self, normalized: str, tables: dict[str, Any]) -> list[str]:
        tokens = set(_words(normalized))
        matched: list[str] = []
        for name in tables:
            name_tokens = set(_tokenize_identifier(name))
            variants: set[str] = set()
            for token in name_tokens | {name.lower()}:
                variants |= _inflections(token)
            if variants & tokens:
                matched.append(name)
        return matched

    def _answer_schema_question(self, normalized: str, tables: dict[str, Any]) -> str:
        if not tables:
            return (
                "No tables are visible in the connected schema yet. Once your database exposes "
                "tables, I can describe columns, keys, and relationships."
            )

        mentioned = self._mentioned_tables(normalized, tables)

        asks_for_columns = bool(re.search(r"\b(?:columns?|fields?)\b", normalized))
        asks_for_relationship = bool(
            re.search(r"\b(?:linked|related|connected|relationship|foreign\s+key)\b", normalized)
        )

        if asks_for_columns and not mentioned:
            return self._columns_for_concept(normalized, tables)

        if asks_for_relationship and len(mentioned) >= 2:
            return self._describe_relationship(mentioned[0], mentioned[1], tables)

        if mentioned and (
            asks_for_columns
            or re.search(r"\b(?:explain|describe|details?|tell\s+me\s+about|keys?)\b", normalized)
        ):
            return self._describe_table(mentioned[0], tables[mentioned[0]])

        if asks_for_columns:
            return self._columns_for_concept(normalized, tables)

        return self._schema_overview(tables)

    def _schema_overview(self, tables: dict[str, Any]) -> str:
        names = list(tables)
        shown = names[:MAX_OVERVIEW_TABLES]
        parts = []
        for name in shown:
            info = tables.get(name) if isinstance(tables.get(name), dict) else {}
            column_count = len(info.get("columns") or [])
            parts.append(f"{name} ({column_count} column{'s' if column_count != 1 else ''})")
        suffix = ""
        if len(names) > len(shown):
            suffix = f" and {len(names) - len(shown)} more"
        return (
            f"The connected database has {len(names)} table{'s' if len(names) != 1 else ''}: "
            + ", ".join(parts)
            + suffix
            + ". Ask me to explain a specific table or how two tables are linked."
        )

    def _describe_table(self, table_name: str, table_info: Any) -> str:
        info = table_info if isinstance(table_info, dict) else {}
        columns = info.get("columns") or []
        primary_keys = {str(pk) for pk in info.get("primary_keys") or []}
        foreign_keys = [fk for fk in info.get("foreign_keys") or [] if isinstance(fk, dict)]

        if not columns:
            return f"The {table_name} table is present, but no column metadata is available."

        lines = []
        for column in columns:
            name = _column_name(column)
            column_type = _column_type(column)
            tags = []
            if name in primary_keys:
                tags.append("PK")
            for fk in foreign_keys:
                if fk.get("column") == name:
                    tags.append(f"FK -> {fk.get('references_table')}.{fk.get('references_column')}")
            tag_text = f" [{', '.join(tags)}]" if tags else ""
            type_text = f" ({column_type})" if column_type else ""
            lines.append(f"- {name}{type_text}{tag_text}")

        return (
            f"The {table_name} table has {len(columns)} column"
            f"{'s' if len(columns) != 1 else ''}:\n" + "\n".join(lines)
        )

    def _describe_relationship(
        self,
        first: str,
        second: str,
        tables: dict[str, Any],
    ) -> str:
        def links(source: str, target: str) -> list[dict[str, Any]]:
            info = tables.get(source)
            if not isinstance(info, dict):
                return []
            return [
                fk
                for fk in info.get("foreign_keys") or []
                if isinstance(fk, dict) and fk.get("references_table") == target
            ]

        pairs = [(first, fk) for fk in links(first, second)] + [
            (second, fk) for fk in links(second, first)
        ]
        if not pairs:
            return (
                f"I couldn't find a direct foreign-key relationship between {first} and {second} "
                "in the cached schema. They may be connected through an intermediate table."
            )

        described = [
            f"{source}.{fk.get('column')} -> {fk.get('references_table')}.{fk.get('references_column')}"
            for source, fk in pairs
        ]
        return (
            f"{first} and {second} are linked by " + " and ".join(described) + ". "
            "You can JOIN them on those key columns."
        )

    def _columns_for_concept(self, normalized: str, tables: dict[str, Any]) -> str:
        concept_text = normalized
        match = re.search(r"\bfor\b\s+(.+)$", normalized)
        if match:
            concept_text = match.group(1)

        concept_tokens = {
            token
            for token in _words(concept_text)
            if len(token) > 2 and token not in _STOPWORDS
        }
        expanded: set[str] = set(concept_tokens)
        for token in list(concept_tokens):
            expanded |= _CONCEPT_SYNONYMS.get(token, set())

        matches: list[str] = []
        for table_name, info in tables.items():
            if not isinstance(info, dict):
                continue
            for column in info.get("columns") or []:
                name = _column_name(column)
                column_tokens: set[str] = set()
                for token in _tokenize_identifier(name):
                    column_tokens |= _inflections(token)
                if column_tokens & expanded:
                    column_type = _column_type(column)
                    type_text = f" ({column_type})" if column_type else ""
                    matches.append(f"{table_name}.{name}{type_text}")

        if not matches:
            return (
                "I couldn't find columns matching that concept in the cached schema. "
                "Try naming a table and I'll list its columns and types."
            )

        return (
            "Columns that look relevant: "
            + ", ".join(matches[:12])
            + ". Pick the most specific one for your calculation."
        )


def respond_to_chat(question: str, schema: Any) -> dict[str, Any]:
    """Convenience wrapper around `DatabaseChatAssistant.respond`."""
    return DatabaseChatAssistant().respond(question, schema)
