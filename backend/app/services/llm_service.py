import json
import logging
import os
import re
import threading
import time
from typing import Any, Optional

from google import genai
from google.genai import types as genai_types
from groq import Groq

logger = logging.getLogger(__name__)

DEFAULT_MAX_PREVIEW_ROWS = 20
DEFAULT_MAX_CELL_CHARS = 200
DEFAULT_MAX_CONTEXT_TURNS = 3
DEFAULT_GROQ_MODEL = "openai/gpt-oss-20b"
DEFAULT_GEMINI_MODEL = "gemini-2.5-flash"
DEFAULT_COOLDOWN_SECONDS = 60
OFF_TOPIC_ERROR_MESSAGE = (
    "Your prompt doesn't appear to be a database query. "
    "Ask a question about your connected tables or columns."
)

_GREETINGS_AND_FILLER = {
    "hi",
    "hai",
    "hii",
    "hello",
    "helo",
    "hey",
    "hola",
    "namaste",
    "yo",
    "sup",
    "ok",
    "okay",
    "thanks",
    "thank you",
    "thx",
    "bye",
    "goodbye",
    "good morning",
    "good afternoon",
    "good evening",
    "how are you",
    "who are you",
    "what can you do",
    "help",
    "test",
    "testing",
}

DDL_ERROR_MESSAGE = (
    "Destructive schema statements (DROP, TRUNCATE) are blocked by BaseWise's SQL safety policy. "
    "BaseWise supports read-only SELECT queries, guarded DML (INSERT/UPDATE/DELETE), and HITL-confirmed CREATE TABLE / ALTER TABLE / CREATE INDEX statements."
)

_DESTRUCTIVE_DDL_VERBS = {"drop", "truncate"}
_DDL_OBJECTS = {"table", "column", "index", "view", "schema", "database", "type", "constraint", "trigger"}


def _is_ddl_intent(question: str) -> bool:
    """Detect natural-language requests for destructive DDL (DROP, TRUNCATE).

    CREATE TABLE and ALTER TABLE requests are allowed through to SQL generation
    and routed through high-risk HITL dry-run confirmation instead of hard-blocking.
    """
    normalized = re.sub(r"[^\w\s]", " ", question).strip().lower()
    normalized = re.sub(r"\s+", " ", normalized)
    if not normalized:
        return False

    tokens = normalized.split()
    has_ddl_verb = any(t in _DESTRUCTIVE_DDL_VERBS for t in tokens)
    if not has_ddl_verb:
        return False
    has_ddl_object = any(t in _DDL_OBJECTS for t in tokens)
    if not has_ddl_object:
        return False

    verb_indices = [i for i, t in enumerate(tokens) if t in _DESTRUCTIVE_DDL_VERBS]
    object_indices = [i for i, t in enumerate(tokens) if t in _DDL_OBJECTS]
    return any(v < o for v in verb_indices for o in object_indices)


def _is_conversational_filler(question: str) -> bool:
    normalized = re.sub(r"[^\w\s]", "", question).strip().lower()
    normalized = re.sub(r"\s+", " ", normalized)
    return not normalized or normalized in _GREETINGS_AND_FILLER

_SECRET_REDACTION_RE = re.compile(
    r"(gsk_[A-Za-z0-9_\-]+|AIza[A-Za-z0-9_\-]+|Bearer\s+[A-Za-z0-9._\-]+|postgres(?:ql)?://[^\s\"']+)",
    re.IGNORECASE,
)


def _redact_secrets(text: str) -> str:
    return _SECRET_REDACTION_RE.sub("[REDACTED]", text)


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


def _format_context_block(
    conversation_context: Optional[list[dict[str, str]]],
    max_turns: int = DEFAULT_MAX_CONTEXT_TURNS,
) -> str:
    """Render recent conversation turns for prompts (most recent last)."""
    recent_turns = (conversation_context or [])[-max_turns:]
    if not recent_turns:
        return ""
    lines = ["RECENT CONVERSATION CONTEXT (most recent last):"]
    for idx, turn in enumerate(recent_turns, start=1):
        turn_q = str(turn.get("question", "")).strip()[:300]
        turn_sql = str(turn.get("sql", "")).strip()[:500]
        lines.append(f"Turn {idx}:")
        lines.append(f"- Question: {turn_q}")
        lines.append(f"- SQL: {turn_sql}")
    return "\n" + "\n".join(lines) + "\n"


def _clamp_confidence(value: Any, default: float = 0.0) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return default
    if number != number:
        return default
    return max(0.0, min(1.0, number))


_PLACEHOLDER_QUERY_RE = re.compile(
    r"^\s*select\s+1(?:\s+as\s+\w+)?\s*;?\s*$",
    re.IGNORECASE,
)


def _is_placeholder_query(sql: Optional[str]) -> bool:
    """Detect no-op placeholder queries that do not actually answer a question."""
    return bool(_PLACEHOLDER_QUERY_RE.match((sql or "").strip()))


_SQL_STATEMENT_START_RE = re.compile(
    r"(?is)(?:"
    r"\bselect\b(?:\s+(?:distinct|all))?\s+[\w\"\'(*]"
    r"|\bwith\s+(?:recursive\s+)?[a-z_][\w$]*\s*(?:\([^)]*\)\s*)?as\s*\("
    r"|\binsert\s+into\b"
    r"|\bupdate\s+(?:only\s+)?[\w\".]+\s+set\b"
    r"|\bdelete\s+from\b"
    r"|\bcreate\s+(?:or\s+replace\s+)?(?:temp(?:orary)?\s+)?(?:unique\s+)?"
    r"(?:table|index|view|schema|sequence|type|trigger|function|materialized\s+view)\b"
    r"|\balter\s+table\b"
    r"|\bdrop\s+(?:table|index|view|schema|sequence|type|database)\b"
    r"|\btruncate\s+(?:table\s+)?[\w\".]+"
    r"|\bgrant\b|\brevoke\b|\bmerge\s+into\b|\bcopy\b"
    r")"
)


def _extract_sql_statement(text: str) -> str:
    """Best-effort SQL extraction from unstructured LLM output."""
    match = _SQL_STATEMENT_START_RE.search(text or "")
    if not match:
        return ""
    sql = match.group(0).strip()
    if "```" in sql:
        sql = sql.split("```", 1)[0].strip()
    return sql.strip("`").strip()


def _parse_sql_candidate(content: Optional[str]) -> dict[str, Any]:
    """Parse a Pass 1 response into `{sql, explanation, confidence_p1, structured}`."""
    if not content or not str(content).strip():
        raise ValueError("LLM returned an empty SQL response")

    text = str(content).strip()
    if text.upper().startswith("OFF_TOPIC"):
        raise ValueError(OFF_TOPIC_ERROR_MESSAGE)

    cleaned = _strip_sql_fences(text)
    if cleaned.upper().startswith("OFF_TOPIC"):
        raise ValueError(OFF_TOPIC_ERROR_MESSAGE)
    try:
        data = json.loads(cleaned)
    except (json.JSONDecodeError, TypeError):
        data = None

    if isinstance(data, dict):
        sql = data.get("sql")
        if isinstance(sql, str) and sql.strip():
            candidate_sql = _strip_sql_fences(sql)
            if candidate_sql.upper().startswith("OFF_TOPIC"):
                raise ValueError(OFF_TOPIC_ERROR_MESSAGE)
            if _is_placeholder_query(candidate_sql):
                raise ValueError(
                    "LLM returned a placeholder query instead of answering the request."
                )
            return {
                "sql": candidate_sql,
                "explanation": str(data.get("explanation") or "").strip(),
                "confidence_p1": _clamp_confidence(data.get("confidence_p1"), default=0.5),
                "structured": True,
            }
        explanation = str(data.get("explanation") or "").strip()
        raise ValueError(explanation or "LLM returned no SQL statement.")

    fallback_sql = _extract_sql_statement(cleaned)
    if _is_placeholder_query(fallback_sql):
        raise ValueError(
            "LLM returned a placeholder query instead of answering the request."
        )
    if not fallback_sql:
        raise ValueError("LLM returned unstructured output with no valid SQL statement.")
    return {
        "sql": fallback_sql,
        "explanation": "Pass 1 returned unstructured output; SQL extracted heuristically.",
        "confidence_p1": 0.4,
        "structured": False,
    }


def _parse_critique(content: Optional[str], fallback_sql: str) -> dict[str, Any]:
    """Parse a Pass 2 response into `{sql, confidence_p2, issues, revised}`."""
    def _keep(reason: str) -> dict[str, Any]:
        return {
            "sql": fallback_sql,
            "confidence_p2": 0.3,
            "issues": [reason],
            "revised": False,
        }

    if not content or not str(content).strip():
        return _keep("Pass 2 returned an empty response.")

    try:
        data = json.loads(_strip_sql_fences(str(content).strip()))
    except (json.JSONDecodeError, TypeError, ValueError):
        return _keep("Pass 2 returned malformed JSON.")

    if not isinstance(data, dict):
        return _keep("Pass 2 returned an unexpected payload.")

    confidence_p2 = _clamp_confidence(data.get("confidence_p2"), default=0.3)
    raw_issues = data.get("issues")
    issues = [str(item) for item in raw_issues] if isinstance(raw_issues, list) else []

    candidate = data.get("sql")
    effective_sql = fallback_sql
    revised = False
    if isinstance(candidate, str) and candidate.strip() and confidence_p2 >= 0.6:
        cleaned = _strip_sql_fences(candidate)
        if (
            cleaned
            and cleaned != fallback_sql.strip()
            and not _is_placeholder_query(cleaned)
            and not cleaned.upper().startswith("OFF_TOPIC")
        ):
            effective_sql = cleaned
            revised = True

    return {
        "sql": effective_sql,
        "confidence_p2": confidence_p2,
        "issues": issues,
        "revised": revised,
    }


def _classify_failover_error(exc: Exception) -> tuple[bool, bool]:
    """
    Determine whether an exception warrants fallback and whether it triggers cooldown.
    Returns `(should_failover, trigger_cooldown)`.
    """
    status_code = getattr(exc, "status_code", None) or getattr(exc, "code", None)
    cls_name = type(exc).__name__.lower()
    msg = str(exc).lower()

    is_rate_limit = (
        status_code == 429
        or "ratelimit" in cls_name
        or "429" in msg
        or "rate limit" in msg
        or "rate_limit" in msg
        or "resource_exhausted" in msg
        or "too many requests" in msg
        or "quota" in msg
        or ("token" in msg and ("exhaust" in msg or "limit" in msg or "exceeded" in msg))
    )
    if is_rate_limit:
        return True, True

    is_transient = (
        status_code in {500, 502, 503, 504}
        or any(tok in cls_name for tok in ("connection", "timeout", "internalserver", "unavailable"))
        or any(
            tok in msg
            for tok in (
                "500",
                "502",
                "503",
                "504",
                "timeout",
                "timed out",
                "connection",
                "service unavailable",
                "bad gateway",
                "temporarily unavailable",
            )
        )
    )
    if is_transient:
        return True, False

    return False, False


class LLMService:
    def __init__(
        self,
        groq_api_key: Optional[str] = None,
        groq_model: Optional[str] = None,
        gemini_api_key: Optional[str] = None,
        gemini_model: Optional[str] = None,
        cooldown_seconds: int = DEFAULT_COOLDOWN_SECONDS,
    ):
        resolved_groq_key = groq_api_key if groq_api_key is not None else os.getenv("GROQ_API_KEY")
        resolved_gemini_key = (
            gemini_api_key if gemini_api_key is not None else os.getenv("GEMINI_API_KEY")
        )

        self.groq_model = groq_model or os.getenv("GROQ_MODEL") or DEFAULT_GROQ_MODEL
        self.model = self.groq_model
        self.gemini_model = gemini_model or os.getenv("GEMINI_MODEL") or DEFAULT_GEMINI_MODEL
        self.cooldown_seconds = max(0, int(cooldown_seconds))

        self.client = Groq(api_key=resolved_groq_key) if resolved_groq_key else None
        self.groq_client = self.client
        self.gemini_client = genai.Client(api_key=resolved_gemini_key) if resolved_gemini_key else None

        self._lock = threading.Lock()
        self._cooldown_until: dict[str, float] = {}
        self.last_provider: Optional[str] = None
        self.last_model: Optional[str] = None

    def _is_in_cooldown_locked(self, provider: str, now: float) -> bool:
        until = self._cooldown_until.get(provider)
        if until is None:
            return False
        if now < until:
            return True
        self._cooldown_until.pop(provider, None)
        return False

    def _invoke_groq(self, system_prompt: str, user_prompt: str) -> str:
        if self.groq_client is None:
            raise ValueError("GROQ_API_KEY is not configured")
        response = self.groq_client.chat.completions.create(
            model=self.groq_model,
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            temperature=0,
        )
        return response.choices[0].message.content

    def _invoke_gemini(self, system_prompt: str, user_prompt: str) -> str:
        if self.gemini_client is None:
            raise ValueError("GEMINI_API_KEY is not configured")
        response = self.gemini_client.models.generate_content(
            model=self.gemini_model,
            contents=user_prompt,
            config=genai_types.GenerateContentConfig(
                system_instruction=system_prompt,
                temperature=0,
            ),
        )
        return getattr(response, "text", None)

    def _call_with_fallback(self, system_prompt: str, user_prompt: str) -> tuple[str, str, str]:
        """
        Invoke primary Groq provider and automatically fail over to Google Gemini on
        rate-limit, transient server, or connection/timeout errors, or during cooldown.
        Returns `(response_text, provider_name, model_name)`.
        """
        if self.groq_client is None and self.gemini_client is None:
            raise ValueError("Neither GROQ_API_KEY nor GEMINI_API_KEY is configured.")

        if self.groq_client is not None:
            with self._lock:
                groq_in_cooldown = self._is_in_cooldown_locked("groq", time.monotonic())

            if not groq_in_cooldown:
                try:
                    content = self._invoke_groq(system_prompt, user_prompt)
                    with self._lock:
                        self.last_provider = "groq"
                        self.last_model = self.groq_model
                    return content, "groq", self.groq_model
                except Exception as exc:
                    should_failover, trigger_cooldown = _classify_failover_error(exc)
                    if trigger_cooldown and self.cooldown_seconds > 0:
                        with self._lock:
                            self._cooldown_until["groq"] = time.monotonic() + self.cooldown_seconds
                    if self.gemini_client is None or not should_failover:
                        raise
                    logger.warning(
                        "Groq request failed (%s: %s); failing over to Gemini (%s).",
                        type(exc).__name__,
                        _redact_secrets(str(exc)),
                        self.gemini_model,
                    )
            else:
                if self.gemini_client is None:
                    raise RuntimeError(
                        "Groq provider is in cooldown and GEMINI_API_KEY is not configured."
                    )
                logger.info(
                    "Groq provider is in cooldown; routing request directly to Gemini (%s).",
                    self.gemini_model,
                )

        content = self._invoke_gemini(system_prompt, user_prompt)
        with self._lock:
            self.last_provider = "gemini"
            self.last_model = self.gemini_model
        return content, "gemini", self.gemini_model

    def generate_sql(
        self,
        question: str,
        schema: dict,
        conversation_context: Optional[list[dict[str, str]]] = None,
        corrections: Optional[list[dict[str, str]]] = None,
    ) -> str:
        if _is_conversational_filler(question):
            raise ValueError(OFF_TOPIC_ERROR_MESSAGE)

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

        correction_block = ""
        if corrections:
            pairs = ", ".join(
                f"`{c['original']}` → `{c['corrected']}`" for c in corrections
            )
            correction_block = (
                f"\nIDENTIFIER INTERPRETATION (use the corrected names exactly): {pairs}\n"
            )

        prompt = f"""
You are the SQL generation engine for Basewise.

Your task is to convert the user's natural-language request
into a valid PostgreSQL SQL statement.

DATABASE SCHEMA:
{schema}
{context_block}{correction_block}USER QUESTION:
{question}

RULES:
1. For SELECT, INSERT, UPDATE, or DELETE against existing tables, use only tables and columns present in the provided schema so existing identifiers are accurate.
2. You ARE explicitly allowed and expected to generate safe PostgreSQL DDL (CREATE TABLE, ALTER TABLE, CREATE INDEX) and DML (INSERT, UPDATE, DELETE), including brand-new table names or columns that are not yet in the provided schema when the user asks for them.
3. When the user names columns without data types (for example 'empid, empname'), infer sensible PostgreSQL types: INTEGER/BIGINT for id-like columns, TEXT for name-like columns, TIMESTAMP for date-like columns, and so on. Make the first id-like column the PRIMARY KEY. Do not leave columns untyped.
4. Never refuse a schema change or DML request merely because its target table or column is absent from the current schema. Generate the requested DDL/DML statement.
4. Generate PostgreSQL-compatible SQL for SELECT, CTE (WITH), window functions, INSERT, UPDATE, DELETE, CREATE TABLE, or ALTER TABLE requests. CREATE INDEX requests are also allowed.
5. Generate only one SQL statement.
6. Do not execute the query.
7. You MAY generate DROP TABLE against a user-requested table; it is allowed but always staged for human-in-the-loop confirmation and NEVER auto-executed. Never DROP or TRUNCATE internal BaseWise tables (users, refresh_tokens, query_history). Never use GRANT, REVOKE, COPY, EXECUTE, or MERGE.
8. CREATE TABLE, ALTER TABLE, and CREATE INDEX statements are allowed and will be gated behind human-in-the-loop dry-run confirmation.
9. For INSERT, UPDATE, and DELETE, include RETURNING * where appropriate so affected records can be verified.
10. Always include a specific, non-tautological WHERE clause for UPDATE and DELETE statements (never omit WHERE or use WHERE 1=1 / WHERE TRUE).
11. Always preserve the exact table name the user asked for; correct only obvious typos when clearly intended. Never invent unrelated table names like 'sample_table' or random columns like 'pname'.
12. If the user asks to CREATE TABLE without specifying any columns, do NOT generate a guessed CREATE TABLE. Return a short clarification asking for the columns (or a suggested schema in text) without executing anything.
13. If the user's request is a greeting, conversational filler, or truly unrelated to databases, SQL, schema, or data, DO NOT fabricate a SQL query or a SELECT ... LIMIT 0 dummy query. Return ONLY the exact token: OFF_TOPIC
14. Do not return OFF_TOPIC for schema design, CREATE TABLE, ALTER TABLE, CREATE INDEX, INSERT, UPDATE, or DELETE requests.
15. Return ONLY the SQL query (or OFF_TOPIC).
16. Do not include markdown code fences.
17. Do not include explanations.

Return the SQL query now.
"""
        content, _, _ = self._call_with_fallback(
            system_prompt=(
                "You generate safe, valid PostgreSQL SQL for read queries, guarded DML, "
                "and HITL-confirmed DDL (CREATE TABLE, ALTER TABLE, CREATE INDEX, DROP TABLE), including "
                "explicitly requested new tables and columns."
            ),
            user_prompt=prompt,
        )
        cleaned = _strip_sql_fences(content)
        if cleaned.strip().upper() == "OFF_TOPIC" or cleaned.strip().upper().startswith("OFF_TOPIC"):
            raise ValueError(OFF_TOPIC_ERROR_MESSAGE)
        if _is_placeholder_query(cleaned):
            raise ValueError(
                "LLM returned a placeholder query instead of answering the request."
            )
        return cleaned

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

The previously generated PostgreSQL SQL statement failed execution. Repair the SQL statement so it answers the user's question accurately while respecting existing schema identifiers and the requested statement type.

DATABASE SCHEMA:
{schema}

USER QUESTION:
{question}

FAILED SQL:
{failed_sql}

DATABASE ERROR:
{db_error}

RULES:
1. For existing tables and columns, use accurate identifiers from the provided schema. For CREATE TABLE, ALTER TABLE, CREATE INDEX, DROP TABLE, and DML requests, new table or column names explicitly requested by the user are allowed even if not present in the current schema.
2. Fix PostgreSQL syntax, column names, table names, joins, or type mismatches shown in the error.
3. Generate only one PostgreSQL SQL statement (SELECT, INSERT, UPDATE, DELETE, CREATE TABLE, ALTER TABLE, CREATE INDEX, or DROP TABLE).
4. Never DROP or TRUNCATE internal BaseWise tables (users, refresh_tokens, query_history). Never use GRANT, REVOKE, COPY, EXECUTE, or MERGE. DROP TABLE against a user table is allowed but HITL-gated.
5. Always include a specific, non-tautological WHERE clause for UPDATE and DELETE statements.
6. Always preserve the exact table name the user asked for; never invent unrelated table names like 'sample_table' or random columns like 'pname'.
7. Return ONLY the repaired SQL query with no markdown code fences or explanations.
"""
        content, _, _ = self._call_with_fallback(
            system_prompt="You repair broken PostgreSQL SQL queries and HITL-gated DDL/DML accurately using schema metadata, including explicitly requested new tables and columns.",
            user_prompt=prompt,
        )
        cleaned = _strip_sql_fences(content)
        if _is_placeholder_query(cleaned):
            raise ValueError(
                "LLM returned a placeholder query instead of repairing the SQL statement."
            )
        return cleaned

    def generate_sql_candidate(
        self,
        question: str,
        schema: Any,
        conversation_context: Optional[list[dict[str, str]]] = None,
        dialect: str = "postgres",
        corrections: Optional[list[dict[str, str]]] = None,
    ) -> dict:
        """Pass 1: generate SQL with an explanation and self-reported confidence."""
        if _is_conversational_filler(question):
            raise ValueError(OFF_TOPIC_ERROR_MESSAGE)

        context_block = _format_context_block(conversation_context)

        correction_block = ""
        if corrections:
            pairs = ", ".join(
                f"`{c['original']}` → `{c['corrected']}`" for c in corrections
            )
            correction_block = (
                f"\nIDENTIFIER INTERPRETATION (use the corrected names exactly): {pairs}\n"
            )

        prompt = f"""
You are the SQL generation engine for Basewise.

Convert the user's natural-language request into a single {dialect} SQL statement.

DATABASE SCHEMA:
{schema}
{context_block}{correction_block}USER QUESTION:
{question}

RULES:
1. For SELECT, INSERT, UPDATE, or DELETE against existing tables, use only tables and columns present in the provided schema so existing identifiers are accurate.
2. You ARE explicitly allowed and expected to generate safe PostgreSQL DDL (CREATE TABLE, ALTER TABLE, CREATE INDEX) and DML (INSERT, UPDATE, DELETE), even for brand-new table names or columns that are not yet in the provided schema when the user asks for them.
3. When the user names columns without data types (for example 'empid, empname'), infer sensible PostgreSQL types: INTEGER/BIGINT for id-like columns, TEXT for name-like columns, TIMESTAMP for date-like columns, and so on. Make the first id-like column the PRIMARY KEY. Do not leave columns untyped.
4. Never return "sql": null merely because a requested new table or column is absent from the schema or because the request changes schema structure. Generate the requested DDL/DML statement.
5. Generate one PostgreSQL-compatible statement for SELECT, CTE (WITH), INSERT, UPDATE, DELETE, CREATE TABLE, ALTER TABLE, CREATE INDEX, or DROP TABLE requests. CREATE INDEX requests are also allowed.
6. Do not execute the query.
7. You MAY generate DROP TABLE against a user-requested table; it is allowed but always staged for human-in-the-loop confirmation and NEVER auto-executed. Never DROP or TRUNCATE internal BaseWise tables (users, refresh_tokens, query_history). Never use GRANT, REVOKE, COPY, EXECUTE, or MERGE.
8. CREATE TABLE, ALTER TABLE, and CREATE INDEX are allowed and will be gated behind human-in-the-loop dry-run confirmation.
9. For INSERT, UPDATE, and DELETE include RETURNING * where appropriate.
10. Always include a specific, non-tautological WHERE clause for UPDATE and DELETE.
11. Always preserve the exact table name the user asked for; correct only obvious typos when clearly intended. Never invent unrelated table names like 'sample_table' or random columns like 'pname'.
12. If the user asks to CREATE TABLE without specifying any columns, do NOT generate a guessed CREATE TABLE. Return a short clarification asking for the columns (or a suggested schema in text) without executing anything.
13. Only if the request is conversational, a greeting, or truly unrelated to databases, SQL, schema, or data, set "sql" to null and explain why in "explanation". Never fabricate a query or return a no-op placeholder statement.

Return ONLY a JSON object with exactly these keys:
{{"sql": "<one SQL statement>", "explanation": "<short reason why this SQL answers the question>", "confidence_p1": <number between 0.0 and 1.0>}}
"""
        last_error: Optional[ValueError] = None
        for attempt in range(2):
            user_prompt = prompt
            if attempt == 1:
                user_prompt = (
                    prompt
                    + "\n\nSTRICT REMINDER: Your previous response contained no usable SQL in the \"sql\" field. "
                    "You MUST return valid PostgreSQL CREATE TABLE SQL. Infer sensible data types for any "
                    "columns named without types, preserve the requested table name (fixing only obvious typos), "
                    "and put the full statement in the \"sql\" field. Do not return empty sql or clarification text."
                )
            content, _, _ = self._call_with_fallback(
                system_prompt=(
                    "You generate safe, valid PostgreSQL SQL for read queries, guarded DML, and "
                    "HITL-confirmed DDL (CREATE TABLE, ALTER TABLE, CREATE INDEX, DROP TABLE) including "
                    "explicitly requested new tables and columns, and report calibrated confidence as strict JSON."
                ),
                user_prompt=user_prompt,
            )
            try:
                return _parse_sql_candidate(content)
            except ValueError as exc:
                msg = str(exc)
                if msg == OFF_TOPIC_ERROR_MESSAGE:
                    raise
                last_error = exc
                if attempt == 0:
                    continue  # retry once with the strict reminder below
                raise
        if last_error is not None:
            raise last_error
        raise ValueError("LLM returned an empty SQL response")

    def critique_sql(
        self,
        question: str,
        sql: str,
        schema: Any,
        conversation_context: Optional[list[dict[str, str]]] = None,
    ) -> dict:
        """Pass 2: review Pass 1 SQL without any database data rows."""
        context_block = _format_context_block(conversation_context)

        prompt = f"""
You are the SQL self-critique reviewer for Basewise.

Review the candidate PostgreSQL SQL below WITHOUT executing it. No database rows are provided.

USER QUESTION:
{question}
{context_block}
DATABASE SCHEMA:
{schema}

CANDIDATE SQL (Pass 1):
{sql}

CHECK:
1. Joins use valid keys and the correct relationship direction.
2. Selected columns exist and actually answer the question.
3. Filters and WHERE conditions match the question.
4. Aggregations and GROUP BY are correct.

RULES:
- Existing tables and columns referenced by SELECT or DML must match the provided schema.
- Explicitly requested new table or column names in CREATE TABLE, ALTER TABLE, or CREATE INDEX are valid even when absent from the current schema; do not reject or rewrite them back to existing tables.
- Preserve the requested statement type: SELECT, guarded INSERT/UPDATE/DELETE (specific non-tautological WHERE for UPDATE/DELETE), or safe HITL-confirmed DDL (CREATE TABLE, ALTER TABLE, CREATE INDEX).
- DDL/DML statements are allowed here because execution requires explicit human-in-the-loop confirmation.
- If you cannot verify correctness, keep the candidate SQL unchanged and lower confidence_p2.
- Return ONLY a JSON object with exactly these keys:
{{"sql": "<revised or unchanged SQL>", "confidence_p2": <number between 0.0 and 1.0>, "issues": ["<issue>"]}}
"""
        content, _, _ = self._call_with_fallback(
            system_prompt=(
                "You rigorously review SQL for correctness against a schema, including guarded DML and HITL-confirmed DDL with new tables, and report calibrated confidence as strict JSON."
            ),
            user_prompt=prompt,
        )
        return _parse_critique(content, fallback_sql=sql)

    def generate_architecture_advisory(
        self,
        question: str,
        schema: Any = None,
        conversation_context: Optional[list[dict[str, str]]] = None,
    ) -> str:
        """Return structured Senior Production Database Architect guidance as Markdown."""
        context_block = _format_context_block(conversation_context)
        schema_context = schema if schema is not None else {"tables": {}}
        prompt = f"""
You are BaseWise's Senior Production Database Architect.

Answer the user's database engineering question with crisp, structured, actionable guidance.

CONNECTED DATABASE SCHEMA:
{schema_context}
{context_block}
USER QUESTION:
{question}

REQUIRED RESPONSE STRUCTURE (use Markdown headings, concise bullet lists, and inline code for identifiers):
### Core Tables
- Propose the essential tables with key columns, data types, primary keys, foreign keys, and important constraints.
### Recommended Indexes
- Recommend B-tree, composite, partial, and GIN indexes where appropriate and explain why each helps.
### Production Trade-offs
- Cover relevant trade-offs such as partitioning, soft deletes, audit logs, idempotency, read replicas, RLS/security, and retention.
### Relation to Your Current Schema
- When connected tables exist (for example orders), explain how the recommended design connects to or improves them.

RULES:
1. You MAY propose brand-new tables, columns, indexes, and constraints that are not present in the connected schema.
2. Never refuse because the requested tables are absent from the current schema.
3. Do not execute anything. If you include DDL, present it only as an optional proposed copyable snippet in a fenced ```sql block; never claim it was executed.
4. Make the guidance specific to the user's domain, scale, consistency, and security needs.
5. Use headings, bullet lists, and inline code so the answer renders cleanly in Markdown. If you include a table, use well-formed GFM pipe tables (`| Col | Col |`) with a separator row (`|---|---|`) and a newline between every row — never cram a table onto a single line.
6. Return only the advisory answer in Markdown.
"""
        answer, _, _ = self._call_with_fallback(
            system_prompt=(
                "You are a Senior Production Database Architect. You produce structured, "
                "production-grade database architecture, schema design, indexing, scaling, "
                "security, and optimization guidance in clean Markdown."
            ),
            user_prompt=prompt,
        )
        if not answer or not str(answer).strip():
            raise ValueError("LLM returned an empty architecture advisory response")
        return str(answer).strip()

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
7. Structure your answer with short paragraphs and use simple bullet points (- ) or numbered lists (1. ) when listing multiple items. Do not cram everything into one inline paragraph.
8. Use **bold** sparingly only for key values or row identifiers.

"""
        answer, _, _ = self._call_with_fallback(
            system_prompt="You summarize SQL query results accurately and concisely in plain English.",
            user_prompt=prompt,
        )
        if not answer or not answer.strip():
            raise ValueError("LLM returned an empty answer response")

        return answer.strip()
