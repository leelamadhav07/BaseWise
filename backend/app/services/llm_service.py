import json
import os
from typing import Any, Optional
from groq import Groq

DEFAULT_MAX_PREVIEW_ROWS = 20
DEFAULT_MAX_CELL_CHARS = 200
DEFAULT_MAX_CONTEXT_TURNS = 3


def _truncate_cell(value: Any, max_chars: int) -> Any:
    """Truncate oversized cell string representations for LLM prompt safety."""
    if value is None:
        return None
    text = str(value)
    if len(text) <= max_chars:
        return value if isinstance(value, (bool, int, float)) else text
    if max_chars > 3:
        return text[: max_chars - 3] + "..."
    return text[:max_chars]


def _strip_sql_fences(sql: Optional[str]) -> str:
    """Validate non-empty SQL response and strip surrounding markdown code fences."""
    if not sql or not sql.strip():
        raise ValueError("LLM returned an empty SQL response")

    cleaned_sql = sql.strip()
    if cleaned_sql.startswith("```"):
        lines = cleaned_sql.splitlines()
        if lines and lines[0].startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip() == "```":
            lines = lines[:-1]
        cleaned_sql = "\n".join(lines).strip()

    if not cleaned_sql:
        raise ValueError("LLM returned an empty SQL response")
    return cleaned_sql


class LLMService:
    def __init__(self):
        api_key = os.getenv("GROQ_API_KEY")
        if not api_key:
            raise ValueError("GROQ_API_KEY is not configured")
        self.client = Groq(api_key=api_key)
        self.model = os.getenv(
            "GROQ_MODEL",
            "openai/gpt-oss-20b"
        )

    def generate_sql(
        self,
        question: str,
        schema: dict,
        conversation_context: Optional[list[dict[str, str]]] = None,
    ) -> str:
        context_block = ""
        recent_turns = (conversation_context or [])[-DEFAULT_MAX_CONTEXT_TURNS:]
        if recent_turns:
            lines = ["RECENT CONVERSATION CONTEXT (most recent last):"]
            for idx, turn in enumerate(recent_turns, start=1):
                turn_q = str(turn.get("question", "")).strip()[:300]
                turn_sql = str(turn.get("sql", "")).strip()[:500]
                lines.append(f"Turn {idx}:")
                lines.append(f"- Question: {turn_q}")
                lines.append(f"- SQL: {turn_sql}")
            context_block = "\n" + "\n".join(lines) + "\n"

        prompt = f"""
You are the SQL generation engine for Basewise.

Your task is to convert the user's natural-language request
into a valid PostgreSQL SQL query.

DATABASE SCHEMA:
{schema}
{context_block}
USER QUESTION:
{question}

RULES:
1. Use ONLY tables and columns present in the provided schema.
2. Never invent tables or columns.
3. Generate PostgreSQL-compatible SQL for SELECT, INSERT, UPDATE, or DELETE requests.
4. Generate only one SQL statement.
5. Do not execute the query.
6. Do not modify the database schema.
7. Never use DDL or privilege statements (DROP, ALTER, CREATE, TRUNCATE,
   GRANT, REVOKE, COPY, EXECUTE, or MERGE).
8. For INSERT, UPDATE, and DELETE, include RETURNING * where appropriate so affected records can be verified.
9. Always include a specific, non-tautological WHERE clause for UPDATE and DELETE statements (never omit WHERE or use WHERE 1=1 / WHERE TRUE).
10. Return ONLY the SQL query.
11. Do not include markdown code fences.
12. Do not include explanations.

Return the SQL query now.
"""
        response = self.client.chat.completions.create(
            model=self.model,
            messages=[
                {
                    "role": "system",
                    "content": "You generate safe, valid PostgreSQL SQL queries for read and controlled data-modification requests."
                },
                {
                    "role": "user",
                    "content": prompt
                }
            ],
            temperature=0
        )

        return _strip_sql_fences(response.choices[0].message.content)

    def fix_sql(
        self,
        question: str,
        schema: Any,
        failed_sql: str,
        db_error: str,
    ) -> str:
        """Repair a failed PostgreSQL SQL query using schema metadata and the sanitized DB error."""
        prompt = f"""
You are the SQL self-correction engine for Basewise.

The previously generated PostgreSQL SQL query failed execution. Repair the SQL query so it answers the user's question accurately using ONLY tables and columns present in the provided schema.

DATABASE SCHEMA:
{schema}

USER QUESTION:
{question}

FAILED SQL:
{failed_sql}

DATABASE ERROR:
{db_error}

RULES:
1. Use ONLY tables and columns present in the provided schema.
2. Fix PostgreSQL syntax, column names, table names, joins, or type mismatches shown in the error.
3. Generate only one PostgreSQL SQL statement (SELECT, INSERT, UPDATE, or DELETE).
4. Never use DDL or privilege statements (DROP, ALTER, CREATE, TRUNCATE, GRANT, REVOKE, COPY, EXECUTE, or MERGE).
5. Always include a specific, non-tautological WHERE clause for UPDATE and DELETE statements.
6. Return ONLY the repaired SQL query with no markdown code fences or explanations.
"""
        response = self.client.chat.completions.create(
            model=self.model,
            messages=[
                {
                    "role": "system",
                    "content": "You repair broken PostgreSQL SQL queries accurately using only the provided schema.",
                },
                {
                    "role": "user",
                    "content": prompt,
                },
            ],
            temperature=0,
        )

        return _strip_sql_fences(response.choices[0].message.content)

    def generate_answer(
        self,
        question: str,
        sql: str,
        result_preview: dict,
        max_preview_rows: int = DEFAULT_MAX_PREVIEW_ROWS,
        max_cell_chars: int = DEFAULT_MAX_CELL_CHARS,
    ) -> str:
        """Summarize query results into a concise natural-language answer using a capped preview."""
        columns = list(result_preview.get("columns", []))
        raw_rows = list(result_preview.get("rows", []))
        row_count = result_preview.get("row_count", len(raw_rows))
        rows_affected = result_preview.get("rows_affected")
        truncated = bool(result_preview.get("truncated", False))

        effective_max_rows = max(0, max_preview_rows)
        capped_rows = [
            [_truncate_cell(cell, max_cell_chars) for cell in row]
            for row in raw_rows[:effective_max_rows]
        ]
        bounded_preview: dict[str, Any] = {
            "columns": columns,
            "rows": capped_rows,
            "row_count": row_count,
            "preview_row_count": len(capped_rows),
            "truncated": truncated or len(raw_rows) > effective_max_rows,
        }
        if rows_affected is not None:
            bounded_preview["rows_affected"] = rows_affected
        preview_json = json.dumps(bounded_preview, ensure_ascii=False, default=str)

        prompt = f"""
You are the result summarization assistant for Basewise.

Answer the user's question clearly and concisely based ONLY on the SQL query and the previewed query results below.

USER QUESTION:
{question}

EXECUTED SQL:
{sql}

RESULT PREVIEW (JSON):
{preview_json}

RULES:
1. Base your answer strictly on the provided result preview, row_count, and rows_affected (if present).
2. For INSERT, UPDATE, or DELETE queries, clearly state how many rows were inserted, updated, or deleted alongside any returned rows.
3. Do not invent values not present in the preview.
4. If truncated is true, briefly note that the summary reflects the returned/previewed subset of rows.
5. Keep the answer concise, direct, and easy for a non-technical user to read.
6. Do not include markdown code fences.
"""
        response = self.client.chat.completions.create(
            model=self.model,
            messages=[
                {
                    "role": "system",
                    "content": "You summarize SQL query results accurately and concisely in plain English.",
                },
                {
                    "role": "user",
                    "content": prompt,
                },
            ],
            temperature=0,
        )

        answer = response.choices[0].message.content
        if not answer or not answer.strip():
            raise ValueError("LLM returned an empty answer response")

        return answer.strip()
