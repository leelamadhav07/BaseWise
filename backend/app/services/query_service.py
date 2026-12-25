import hashlib
import inspect
import logging
import os
from pathlib import Path
import re
import secrets
import threading
import time
from typing import Any, Optional

import difflib

from app.core.app_state_db import get_app_database_url
from app.dependencies.database import get_database, resolve_user_database
from app.services.chart_selector import ChartSelector
from app.services.chat_assistant import KIND_OFF_TOPIC, DatabaseChatAssistant
from app.services.confidence import compute_confidence
from app.services.history_service import DEFAULT_HISTORY_DB_PATH, HistoryService
from app.services.intent_router import (
    ARCHITECTURE_ADVISORY as ARCHITECTURE_ADVISORY_ROUTE,
    CONVERSATIONAL as CONVERSATIONAL_ROUTE,
    OFF_TOPIC as OFF_TOPIC_ROUTE,
    IntentRouter,
)
from app.services.schema_selector import (
    SchemaSelector,
    _collect_schema_names,
    _is_internal_app_table,
    correct_identifiers,
)
from app.services.schema_service import SchemaService
from app.services.llm_service import (
    DEFAULT_MAX_PREVIEW_ROWS,
    LLMService,
    OFF_TOPIC_ERROR_MESSAGE,
    _is_placeholder_query,
)
from app.services.sql_safety_service import SQLSafetyService
from app.services.sql_execution_service import SQLExecutionService, SQLExecutionError
from app.services.sql_validation import (
    extract_table_names,
    should_skip_pass2,
    statement_kind,
    static_validate,
)


logger = logging.getLogger(__name__)

DEFAULT_AUTO_EXECUTE_MAX_RISK = 20
DEFAULT_MAX_AUTO_ROWS = 50
DEFAULT_CONFIRMATION_TTL_SECONDS = 300
DEFAULT_MAX_SQL_RETRIES = 2
DML_OPERATIONS = {"INSERT", "UPDATE", "DELETE"}
DDL_OPERATIONS = {"CREATE", "ALTER", "DROP"}
MUTATION_OPERATIONS = DML_OPERATIONS | DDL_OPERATIONS

_CREATE_TABLE_RE = re.compile(r"\bcreate\s+table\b", re.IGNORECASE)

_DB_URL_RE = re.compile(r"postgres(?:ql)?://[^\s\"']+", re.IGNORECASE)
_SECRET_KV_RE = re.compile(r"(password|passwd|secret|api_key)\s*=\s*[^\s,;]+", re.IGNORECASE)

_default_history_lock = threading.Lock()
_default_history_service: Optional[HistoryService] = None
_default_history_path: Optional[str] = None


def _sanitize_db_error(error_text: str) -> str:
    """Remove connection URLs and credential substrings before sending DB errors to LLM."""
    cleaned = _DB_URL_RE.sub("[REDACTED_DB_URL]", error_text)
    cleaned = _SECRET_KV_RE.sub(r"\1=[REDACTED]", cleaned)
    return cleaned.strip()[:500]


def get_default_history_service() -> HistoryService:
    """Return a shared HistoryService scoped to the configured app-state store."""
    global _default_history_service, _default_history_path
    app_url = get_app_database_url()
    if app_url:
        target_key = f"postgres:{hashlib.sha256(app_url.encode('utf-8')).hexdigest()}"
    else:
        target_key = str(Path(os.getenv("HISTORY_DB_PATH") or DEFAULT_HISTORY_DB_PATH))
    with _default_history_lock:
        if _default_history_service is None or _default_history_path != target_key:
            _default_history_service = HistoryService(
                db_path=None if app_url else Path(target_key)
            )
            _default_history_path = target_key
        return _default_history_service


class QueryService:
    def __init__(
        self,
        llm_service: Optional[LLMService] = None,
        sql_safety_service: Optional[SQLSafetyService] = None,
        sql_execution_service: Optional[SQLExecutionService] = None,
        history_service: Optional[HistoryService] = None,
        auto_execute_max_risk: int = DEFAULT_AUTO_EXECUTE_MAX_RISK,
        max_auto_rows: int = DEFAULT_MAX_AUTO_ROWS,
        confirmation_ttl_seconds: int = DEFAULT_CONFIRMATION_TTL_SECONDS,
        max_sql_retries: int = DEFAULT_MAX_SQL_RETRIES,
        intent_router: Optional[IntentRouter] = None,
        schema_selector: Optional[SchemaSelector] = None,
        chart_selector: Optional[ChartSelector] = None,
        chat_assistant: Optional[DatabaseChatAssistant] = None,
    ):
        self.llm_service = llm_service or LLMService()
        self.sql_safety_service = sql_safety_service or SQLSafetyService()
        self.sql_execution_service = sql_execution_service or SQLExecutionService()
        self.history_service = (
            history_service if history_service is not None else get_default_history_service()
        )
        self.intent_router = intent_router or IntentRouter()
        self.schema_selector = schema_selector or SchemaSelector()
        self.chart_selector = chart_selector or ChartSelector()
        self.chat_assistant = chat_assistant or DatabaseChatAssistant()
        self.auto_execute_max_risk = auto_execute_max_risk
        self.max_auto_rows = max_auto_rows
        self.confirmation_ttl_seconds = confirmation_ttl_seconds
        self.max_sql_retries = max(0, int(max_sql_retries))
        self._pending_confirmations: dict[str, dict[str, Any]] = {}
        self._lock = threading.Lock()

    def process_question(
        self,
        question: str,
        user_id: Optional[int] = None,
        use_context: bool = True,
    ) -> dict:
        database = resolve_user_database(get_database, user_id)
        route = self.intent_router.route(question)

        if route == ARCHITECTURE_ADVISORY_ROUTE:
            schema_service = (
                SchemaService(database, user_id=user_id)
                if "user_id" in inspect.signature(SchemaService).parameters
                else SchemaService(database)
            )
            full_schema = schema_service.get_schema()
            return self._handle_architecture_advisory(
                question,
                full_schema,
                user_id=user_id,
                use_context=use_context,
            )

        # Gate DDL/natural-language schema-altering requests at the service layer,
        # before any LLM call, so mocked LLMs cannot bypass the safety policy.
        if route == OFF_TOPIC_ROUTE:
            return self._handle_off_topic(question)

        schema_service = (
            SchemaService(database, user_id=user_id)
            if "user_id" in inspect.signature(SchemaService).parameters
            else SchemaService(database)
        )
        full_schema = schema_service.get_schema()

        # Auto-correct misspelled table/column mentions against the live schema.
        _correction = correct_identifiers(question, full_schema)
        corrected_question = _correction["corrected_question"]
        corrections = _correction["corrections"]

        if route == CONVERSATIONAL_ROUTE:
            return self._handle_conversational(question, full_schema, route)

        conversation_context = self._get_user_context(user_id=user_id, use_context=use_context)
        selection = self._select_schema(
            full_schema,
            corrected_question,
            conversation_context,
            schema_service,
        )
        schema = selection["schema"]
        selected_tables = selection["selected_tables"]

        try:
            current_sql, pipeline_meta = self._generate_initial_sql(
                question=corrected_question,
                schema=schema,
                full_schema=full_schema,
                conversation_context=conversation_context,
                route=route,
                selected_tables=selected_tables,
                corrections=corrections,
            )
        except ValueError as exc:
            if str(exc) == OFF_TOPIC_ERROR_MESSAGE:
                return self._handle_off_topic(question)
            if (
                _CREATE_TABLE_RE.search(question or "")
                and ("empty SQL" in str(exc) or "no SQL statement" in str(exc))
            ):
                # User asked to CREATE TABLE but provided no usable columns (or the LLM
                # could not infer them). Return a friendly clarification in the Answer
                # card instead of a yellow Execution Notice.
                return self._chat_response(
                    question,
                    "I can help you create that table. Please specify the columns and their data types "
                    "(for example: 'id INTEGER PRIMARY KEY, name TEXT NOT NULL'), and I'll generate the "
                    "CREATE TABLE statement for your confirmation.",
                    "clarification",
                )
            response = self._handle_generation_error(
                question=question,
                message=str(exc),
                route=route,
                selected_tables=selected_tables,
            )
            self._record_history_safe(response, status="error", user_id=user_id)
            return response

        llm_provider, llm_model = self._get_llm_metadata()
        retries_used = 0
        attempted_sql = {current_sql}

        while True:
            assessment = self._assess_sql(current_sql, schema=full_schema)
            if not assessment["safe"]:
                # CRITICAL INVARIANT: Never execute unsafe initial or repaired SQL
                response = self._build_response(
                    question=question,
                    sql=current_sql,
                    safe=False,
                    message=assessment["message"],
                    assessment=assessment,
                    retries_used=retries_used,
                    llm_provider=llm_provider,
                    llm_model=llm_model,
                    pipeline_meta=pipeline_meta,
                )
                self._record_history_safe(response, status="blocked", user_id=user_id)
                return response

            operation = assessment["operation"]
            is_mutation = operation in MUTATION_OPERATIONS
            is_ddl = operation in DDL_OPERATIONS
            risk_score = assessment["risk_score"]

            # Never auto-execute write DML/DDL during POST /query/.
            # On Supabase OAuth adapters, skip hitting the write endpoint until user confirms
            # so missing `database:write` scope never blocks staging the preview card.
            if risk_score > self.auto_execute_max_risk:
                is_oauth_adapter = getattr(database, "connection_mode", None) == "oauth"
                estimated_rows: Optional[int] = None
                if not is_oauth_adapter:
                    try:
                        dry_result = self.sql_execution_service.execute(
                            database,
                            current_sql,
                            is_mutation=True,
                            dry_run=True,
                        )
                        estimated_rows = int(dry_result.get("rows_affected") or 0)
                    except SQLExecutionError as e:
                        repaired = self._attempt_sql_repair(
                            question=question,
                            schema=schema,
                            failed_sql=current_sql,
                            error=e,
                            retries_used=retries_used,
                            attempted_sql=attempted_sql,
                        )
                        if repaired is not None:
                            attempted_sql.add(repaired)
                            current_sql = repaired
                            llm_provider, llm_model = self._get_llm_metadata()
                            retries_used += 1
                            continue
                        response = self._build_response(
                            question=question,
                            sql=current_sql,
                            safe=True,
                            message=str(e),
                            assessment=assessment,
                            retries_used=retries_used,
                            llm_provider=llm_provider,
                            llm_model=llm_model,
                            pipeline_meta=pipeline_meta,
                        )
                        self._record_history_safe(response, status="error", user_id=user_id)
                        return response

                token = self._store_confirmation(
                    question=question,
                    sql=current_sql,
                    assessment=assessment,
                    estimated_rows_affected=estimated_rows,
                    user_id=user_id,
                    retries_used=retries_used,
                    llm_provider=llm_provider,
                    llm_model=llm_model,
                    pipeline_meta=pipeline_meta,
                )
                if is_ddl:
                    prompt_msg = (
                        f"Schema DDL confirmation required before executing {operation} "
                        f"(risk level: {assessment['risk_level']}, score: {risk_score})."
                    )
                elif estimated_rows is not None:
                    prompt_msg = (
                        f"Confirmation required before executing {operation} "
                        f"(risk level: {assessment['risk_level']}, score: {risk_score}). "
                        f"Dry-run estimated {estimated_rows} row(s) affected."
                    )
                else:
                    prompt_msg = (
                        f"Review and confirm this {operation} statement "
                        f"(risk level: {assessment['risk_level']}, score: {risk_score}) before executing it."
                    )
                response = self._build_response(
                    question=question,
                    sql=current_sql,
                    safe=True,
                    message=prompt_msg,
                    assessment=assessment,
                    requires_confirmation=True,
                    confirmation_token=token,
                    estimated_rows_affected=estimated_rows,
                    retries_used=retries_used,
                    llm_provider=llm_provider,
                    llm_model=llm_model,
                    pipeline_meta=pipeline_meta,
                )
                self._record_history_safe(response, status="confirmation_required", user_id=user_id)
                return response

            # Low-risk query (<= auto_execute_max_risk): execute directly (with blast-radius cap for DML)
            try:
                if is_mutation:
                    result = self.sql_execution_service.execute(
                        database,
                        current_sql,
                        is_mutation=True,
                        max_commit_rows=self.max_auto_rows,
                    )
                else:
                    result = self.sql_execution_service.execute(database, current_sql)
            except SQLExecutionError as e:
                repaired = self._attempt_sql_repair(
                    question=question,
                    schema=schema,
                    failed_sql=current_sql,
                    error=e,
                    retries_used=retries_used,
                    attempted_sql=attempted_sql,
                )
                if repaired is not None:
                    attempted_sql.add(repaired)
                    current_sql = repaired
                    llm_provider, llm_model = self._get_llm_metadata()
                    retries_used += 1
                    continue
                response = self._build_response(
                    question=question,
                    sql=current_sql,
                    safe=True,
                    message=str(e),
                    assessment=assessment,
                    retries_used=retries_used,
                    llm_provider=llm_provider,
                    llm_model=llm_model,
                    pipeline_meta=pipeline_meta,
                )
                self._record_history_safe(response, status="error", user_id=user_id)
                return response

            if result.get("limit_exceeded"):
                estimated_rows = int(result.get("rows_affected") or 0)
                token = self._store_confirmation(
                    question=question,
                    sql=current_sql,
                    assessment=assessment,
                    estimated_rows_affected=estimated_rows,
                    user_id=user_id,
                    retries_used=retries_used,
                    llm_provider=llm_provider,
                    llm_model=llm_model,
                    pipeline_meta=pipeline_meta,
                )
                prompt_msg = (
                    f"Confirmation required: {operation} would affect {estimated_rows} row(s), "
                    f"exceeding the auto-execute limit of {self.max_auto_rows}."
                )
                response = self._build_response(
                    question=question,
                    sql=current_sql,
                    safe=True,
                    message=prompt_msg,
                    assessment=assessment,
                    requires_confirmation=True,
                    confirmation_token=token,
                    estimated_rows_affected=estimated_rows,
                    retries_used=retries_used,
                    llm_provider=llm_provider,
                    llm_model=llm_model,
                    pipeline_meta=pipeline_meta,
                )
                self._record_history_safe(response, status="confirmation_required", user_id=user_id)
                return response

            clean_result = self._strip_internal_execution_keys(result)
            answer = self._build_answer(question, current_sql, operation, clean_result)
            response = self._build_response(
                question=question,
                sql=current_sql,
                safe=True,
                message=assessment["message"],
                assessment=assessment,
                result=clean_result,
                answer=answer,
                retries_used=retries_used,
                llm_provider=llm_provider,
                llm_model=llm_model,
                pipeline_meta=pipeline_meta,
                chart_spec=self._select_chart(clean_result, is_mutation=is_mutation),
                execution_succeeded=True,
            )
            if is_ddl:
                invalidator = getattr(SchemaService, "invalidate_cache", None)
                if invalidator is not None:
                    invalidator(database=database, user_id=user_id)
            self._record_history_safe(response, status="executed", user_id=user_id)
            return response

    def _handle_architecture_advisory(
        self,
        question: str,
        schema: Any,
        *,
        user_id: Optional[int] = None,
        use_context: bool = True,
    ) -> dict[str, Any]:
        tables = schema.get("tables") if isinstance(schema, dict) else None
        visible_tables = {
            str(name): info
            for name, info in (tables.items() if isinstance(tables, dict) else [])
            if not _is_internal_app_table(name, info)
        }
        visible_schema = {"tables": visible_tables}
        selected_tables = list(visible_tables)
        conversation_context = self._get_user_context(
            user_id=user_id,
            use_context=use_context,
        )

        answer: Any = None
        try:
            method = getattr(self.llm_service, "generate_architecture_advisory", None)
            if callable(method):
                if conversation_context:
                    try:
                        answer = method(
                            question=question,
                            schema=visible_schema,
                            conversation_context=conversation_context,
                        )
                    except TypeError:
                        answer = method(question=question, schema=visible_schema)
                else:
                    answer = method(question=question, schema=visible_schema)
        except Exception as exc:
            logger.warning("Architecture advisory generation failed: %s", exc)
            answer = None

        if not isinstance(answer, str) or not answer.strip():
            response = self._handle_generation_error(
                question=question,
                message="Unable to generate database architecture guidance for this request.",
                route=ARCHITECTURE_ADVISORY_ROUTE,
                selected_tables=selected_tables,
            )
            self._record_history_safe(response, status="error", user_id=user_id)
            return response

        llm_provider, llm_model = self._get_llm_metadata()
        response = self._build_response(
            question=question,
            sql=None,
            safe=True,
            message="",
            assessment={"risk_score": None, "risk_level": None, "risk_reasons": None},
            answer=answer.strip(),
            llm_provider=llm_provider,
            llm_model=llm_model,
            pipeline_meta={
                "route": ARCHITECTURE_ADVISORY_ROUTE,
                "selected_tables": selected_tables,
                "p1": None,
                "p2": None,
                "review_skipped": True,
                "veto_reasons": [],
            },
        )
        response["status"] = "advisory"
        response["rows"] = []
        response["columns"] = []
        response["chart_spec"] = None
        return response

    def _handle_conversational(self, question: str, schema: Any, route: str) -> dict[str, Any]:
        chat = self.chat_assistant.respond(question, schema)
        effective_route = OFF_TOPIC_ROUTE if chat.get("kind") == KIND_OFF_TOPIC else route
        return self._chat_response(question, chat["message"], effective_route)

    def _handle_off_topic(self, question: str) -> dict[str, Any]:
        return self._chat_response(
            question,
            self.chat_assistant.off_topic_message(),
            OFF_TOPIC_ROUTE,
        )

    def _handle_generation_error(
        self,
        *,
        question: str,
        message: str,
        route: str,
        selected_tables: list[str],
    ) -> dict[str, Any]:
        error_message = message.strip() or "Unable to generate a valid SQL query for this request."
        response = QueryService._build_response(
            question=question,
            sql=None,
            safe=True,
            message=error_message,
            assessment={"risk_score": None, "risk_level": None, "risk_reasons": None},
            pipeline_meta={
                "route": route,
                "selected_tables": list(selected_tables),
                "p1": None,
                "p2": None,
                "review_skipped": True,
                "veto_reasons": [],
            },
        )
        response["status"] = "error"
        response["rows"] = []
        response["columns"] = []
        response["chart_spec"] = None
        return response

    @staticmethod
    def _chat_response(question: str, message: str, route: str) -> dict[str, Any]:
        response = QueryService._build_response(
            question=question,
            sql=None,
            safe=True,
            message="",
            assessment={"risk_score": None, "risk_level": None, "risk_reasons": None},
            answer=message,
            pipeline_meta={
                "route": route,
                "selected_tables": [],
                "p1": None,
                "p2": None,
                "review_skipped": True,
                "veto_reasons": [],
            },
        )
        response["status"] = (
            "off_topic" if route == OFF_TOPIC_ROUTE else "conversational"
        )
        response["rows"] = []
        response["columns"] = []
        response["chart_spec"] = None
        return response

    def _select_schema(
        self,
        schema: Any,
        question: str,
        conversation_context: Optional[list[dict[str, str]]],
        schema_service: Any,
    ) -> dict[str, Any]:
        try:
            selection = self.schema_selector.select(
                schema,
                question,
                conversation_context,
                row_count_provider=lambda: self._get_row_counts(schema_service),
            )
        except Exception as exc:
            logger.warning("Schema selection failed; using the full schema: %s", exc)
            tables = schema.get("tables", {}) if isinstance(schema, dict) else {}
            return {
                "schema": schema,
                "selected_tables": list(tables) if isinstance(tables, dict) else [],
            }

        selected_schema = selection.get("schema") if isinstance(selection, dict) else None
        selected_tables = selection.get("selected_tables") if isinstance(selection, dict) else None
        return {
            "schema": selected_schema if isinstance(selected_schema, dict) else schema,
            "selected_tables": selected_tables if isinstance(selected_tables, list) else [],
        }

    def _get_row_counts(self, schema_service: Any) -> Optional[dict[str, int]]:
        try:
            counts = schema_service.get_row_counts()
        except Exception:
            return None
        if not isinstance(counts, dict):
            return None
        return {
            str(name): int(count)
            for name, count in counts.items()
            if isinstance(count, (int, float)) and not isinstance(count, bool)
        }

    def _generate_initial_sql(
        self,
        *,
        question: str,
        schema: Any,
        full_schema: Any,
        conversation_context: Optional[list[dict[str, str]]],
        route: str,
        selected_tables: list[str],
        corrections: Optional[list[dict[str, str]]] = None,
    ) -> tuple[str, dict[str, Any]]:
        pipeline_meta: dict[str, Any] = {
            "route": route,
            "selected_tables": list(selected_tables),
            "p1": None,
            "p2": None,
            "review_skipped": True,
            "veto_reasons": [],
            "identifier_corrections": list(corrections or []),
        }

        candidate = self._try_generate_candidate(
            question, schema, conversation_context, corrections=corrections
        )
        if candidate is None:
            if conversation_context:
                sql = self.llm_service.generate_sql(
                    question=question,
                    schema=schema,
                    conversation_context=conversation_context,
                    corrections=corrections,
                )
            else:
                sql = self.llm_service.generate_sql(
                    question=question, schema=schema, corrections=corrections
                )
            return sql, pipeline_meta

        sql = candidate["sql"]
        p1 = candidate["confidence_p1"]
        pipeline_meta["p1"] = p1

        static_result = static_validate(sql, full_schema)
        pipeline_meta["veto_reasons"] = list(static_result.get("veto_reasons") or [])

        # Targeted auto-repair: if the validator flags an unknown table/column,
        # substitute the closest valid schema name and re-validate once.
        if static_result.get("veto_reasons"):
            repaired = self._repair_unknown_identifiers(sql, static_result, full_schema)
            if repaired is not None and repaired != sql:
                revalidated = static_validate(repaired, full_schema)
                if revalidated.get("ok"):
                    sql = repaired
                    static_result = revalidated
                    pipeline_meta["veto_reasons"] = list(
                        revalidated.get("veto_reasons") or []
                    )

        if not candidate.get("structured", False):
            pipeline_meta["veto_reasons"].append(
                "Pass 1 output was unstructured; self-critique was skipped."
            )
            return sql, pipeline_meta

        if should_skip_pass2(sql, static_result, p1):
            return sql, pipeline_meta

        critique = self._try_critique(question, sql, schema, conversation_context)
        if critique is None:
            return sql, pipeline_meta

        pipeline_meta["p2"] = critique["confidence_p2"]
        pipeline_meta["review_skipped"] = False
        return critique["sql"] or sql, pipeline_meta

    def _try_generate_candidate(
        self,
        question: str,
        schema: Any,
        conversation_context: Optional[list[dict[str, str]]],
        corrections: Optional[list[dict[str, str]]] = None,
    ) -> Optional[dict[str, Any]]:
        method = getattr(self.llm_service, "generate_sql_candidate", None)
        if not callable(method):
            return None
        try:
            accepts_corrections = "corrections" in inspect.signature(method).parameters
        except (TypeError, ValueError):
            accepts_corrections = False
        try:
            extra = {"corrections": corrections} if (accepts_corrections and corrections) else {}
            if conversation_context:
                result = method(
                    question=question,
                    schema=schema,
                    conversation_context=conversation_context,
                    **extra,
                )
            else:
                result = method(question=question, schema=schema, **extra)
        except ValueError:
            raise
        except Exception as exc:
            logger.warning("Structured SQL generation failed; falling back: %s", exc)
            return None

        if not isinstance(result, dict):
            return None
        sql = result.get("sql")
        if not isinstance(sql, str) or not sql.strip():
            return None
        if _is_placeholder_query(sql):
            raise ValueError(
                "LLM returned a placeholder query instead of answering the request."
            )
        try:
            p1 = float(result.get("confidence_p1"))
        except (TypeError, ValueError):
            p1 = 0.5
        return {
            "sql": sql,
            "confidence_p1": max(0.0, min(1.0, p1)),
            "structured": bool(result.get("structured", True)),
        }

    def _repair_unknown_identifiers(
        self,
        sql: str,
        static_result: dict[str, Any],
        full_schema: Any,
    ) -> Optional[str]:
        """Substitute the closest valid schema name for each vetoed unknown table/column.

        Returns the repaired SQL, or None when no confident substitution exists.
        """
        tables, columns = _collect_schema_names(full_schema)
        all_names = {**tables, **columns}
        candidate_names = list(all_names.keys())

        repaired = sql
        changed = False
        for reason in static_result.get("veto_reasons") or []:
            match = re.search(r"'(?P<name>[A-Za-z_][A-Za-z0-9_]*)'", reason)
            if not match:
                continue
            name = match.group("name").lower()
            if name in all_names:
                continue
            close = difflib.get_close_matches(name, candidate_names, n=1, cutoff=0.72)
            if not close:
                continue
            replacement = close[0]
            pattern = rf"(?<![A-Za-z0-9_]){re.escape(name)}(?![A-Za-z0-9_])"
            new_sql = re.sub(pattern, replacement, repaired)
            if new_sql != repaired:
                repaired = new_sql
                changed = True

        return repaired if changed else None

    def _try_critique(
        self,
        question: str,
        sql: str,
        schema: Any,
        conversation_context: Optional[list[dict[str, str]]],
    ) -> Optional[dict[str, Any]]:
        method = getattr(self.llm_service, "critique_sql", None)
        if not callable(method):
            return None
        try:
            if conversation_context:
                result = method(
                    question=question,
                    sql=sql,
                    schema=schema,
                    conversation_context=conversation_context,
                )
            else:
                result = method(question=question, sql=sql, schema=schema)
        except Exception as exc:
            logger.warning("Pass 2 self-critique failed: %s", exc)
            return None

        if not isinstance(result, dict):
            return None
        try:
            p2 = float(result.get("confidence_p2"))
        except (TypeError, ValueError):
            return None
        revised = result.get("sql")
        if isinstance(revised, str) and revised.strip() and not _is_placeholder_query(revised):
            effective_sql = revised
        else:
            effective_sql = sql
        return {
            "sql": effective_sql,
            "confidence_p2": max(0.0, min(1.0, p2)),
        }

    def _select_chart(self, result: Any, is_mutation: bool) -> Optional[dict[str, Any]]:
        if is_mutation or not isinstance(result, dict):
            return None
        columns = result.get("columns")
        rows = result.get("rows")
        if not isinstance(columns, list) or not isinstance(rows, list) or not columns or not rows:
            return None
        try:
            spec = self.chart_selector.select_chart(columns, rows)
        except Exception:
            return None
        return spec if isinstance(spec, dict) else None

    @staticmethod
    def _schema_for_sql(schema: Any, sql: str) -> Any:
        tables = schema.get("tables") if isinstance(schema, dict) else None
        if not isinstance(tables, dict) or not tables:
            return schema
        narrowed = {
            name: tables[name]
            for name in extract_table_names(sql)
            if name in tables
        }
        return {"tables": narrowed} if narrowed else schema

    def _should_abort_repair(self, failed_sql: str, repaired_sql: str) -> bool:
        failed_kind = statement_kind(failed_sql)
        repaired_kind = statement_kind(repaired_sql)
        if failed_kind == repaired_kind:
            return False

        assessment = self._assess_sql(repaired_sql)
        if not assessment.get("safe"):
            return False
        if (
            assessment.get("operation") in MUTATION_OPERATIONS
            and int(assessment.get("risk_score") or 0) >= 50
        ):
            return False

        logger.info(
            "Aborting SQL repair: statement type changed from %s to %s.",
            failed_kind,
            repaired_kind,
        )
        return True

    def _get_user_context(
        self,
        user_id: Optional[int],
        use_context: bool,
    ) -> Optional[list[dict[str, str]]]:
        if not use_context or user_id is None:
            return None
        try:
            if hasattr(self.history_service, "list_recent_successful_context"):
                turns = self.history_service.list_recent_successful_context(
                    user_id=user_id,
                    limit=3,
                )
                return turns or None
        except Exception as exc:
            logger.warning("Failed to fetch conversation context from history: %s", exc)
        return None

    def _attempt_sql_repair(
        self,
        *,
        question: str,
        schema: Any,
        failed_sql: str,
        error: SQLExecutionError,
        retries_used: int,
        attempted_sql: Optional[set[str]] = None,
    ) -> Optional[str]:
        if retries_used >= self.max_sql_retries:
            return None
        if not hasattr(self.llm_service, "fix_sql"):
            return None
        sanitized_error = _sanitize_db_error(str(error))
        try:
            repaired_sql = self.llm_service.fix_sql(
                question=question,
                schema=self._schema_for_sql(schema, failed_sql),
                failed_sql=failed_sql,
                db_error=sanitized_error,
            )
        except Exception as exc:
            logger.warning("SQL self-correction attempt failed: %s", exc)
            return None

        if not isinstance(repaired_sql, str) or not repaired_sql.strip():
            return None
        if attempted_sql is not None:
            previous = {attempt.strip() for attempt in attempted_sql}
            if repaired_sql.strip() in previous:
                logger.info("Aborting SQL repair: the repaired SQL matches a previous attempt.")
                return None
        if self._should_abort_repair(failed_sql, repaired_sql):
            return None
        return repaired_sql

    def confirm_query(self, confirmation_token: str, user_id: Optional[int] = None) -> dict:
        """Execute a previously staged query using its single-use, non-expired token."""
        if not confirmation_token or not confirmation_token.strip():
            raise ValueError("Confirmation token is required.")

        now = time.monotonic()
        with self._lock:
            self._prune_expired_locked(now)
            entry = self._pending_confirmations.get(confirmation_token)
            if entry is None:
                raise ValueError("Invalid, expired, or already used confirmation token.")
            owner_id = entry.get("user_id")
            if owner_id is not None and owner_id != user_id:
                raise LookupError("Confirmation token not found.")

        # Enforce active user database connection before consuming the confirmation token
        database = resolve_user_database(get_database, user_id)

        with self._lock:
            entry = self._pending_confirmations.pop(confirmation_token, None)
            if entry is None:
                raise ValueError("Invalid, expired, or already used confirmation token.")

        if now > entry["expires_at"]:
            raise ValueError("Confirmation token has expired.")

        sql = entry["sql"]
        question = entry["question"]
        assessment = entry["assessment"]
        operation = assessment["operation"]
        is_mutation = operation in MUTATION_OPERATIONS
        retries_used = int(entry.get("retries_used", 0))
        llm_provider = entry.get("llm_provider")
        llm_model = entry.get("llm_model")
        try:
            if is_mutation:
                result = self.sql_execution_service.execute(
                    database,
                    sql,
                    is_mutation=True,
                )
            else:
                result = self.sql_execution_service.execute(database, sql)
        except SQLExecutionError as e:
            err_text = str(e)
            if "database:write" in err_text.lower() or "scope" in err_text.lower():
                friendly_msg = (
                    "Missing Supabase write permission. Enable 'Database: Read & Write' "
                    "(database:write) in Supabase Organization Settings → OAuth Apps, "
                    "then disconnect and reconnect Supabase before confirming."
                )
                new_token = self._store_confirmation(
                    question=question,
                    sql=sql,
                    assessment=assessment,
                    estimated_rows_affected=entry["estimated_rows_affected"],
                    user_id=user_id,
                    retries_used=retries_used,
                    llm_provider=llm_provider,
                    llm_model=llm_model,
                    pipeline_meta=entry.get("pipeline_meta"),
                )
                response = self._build_response(
                    question=question,
                    sql=sql,
                    safe=True,
                    message=friendly_msg,
                    assessment=assessment,
                    requires_confirmation=True,
                    confirmation_token=new_token,
                    estimated_rows_affected=entry["estimated_rows_affected"],
                    retries_used=retries_used,
                    llm_provider=llm_provider,
                    llm_model=llm_model,
                    pipeline_meta=entry.get("pipeline_meta"),
                )
                self._record_history_safe(response, status="error", user_id=user_id)
                return response

            response = self._build_response(
                question=question,
                sql=sql,
                safe=True,
                message=err_text,
                assessment=assessment,
                estimated_rows_affected=entry["estimated_rows_affected"],
                retries_used=retries_used,
                llm_provider=llm_provider,
                llm_model=llm_model,
                pipeline_meta=entry.get("pipeline_meta"),
            )
            self._record_history_safe(response, status="error", user_id=user_id)
            return response

        clean_result = self._strip_internal_execution_keys(result)
        answer = self._build_answer(question, sql, operation, clean_result)
        response = self._build_response(
            question=question,
            sql=sql,
            safe=True,
            message=f"Confirmed {operation} query executed successfully.",
            assessment=assessment,
            result=clean_result,
            answer=answer,
            estimated_rows_affected=entry["estimated_rows_affected"],
            retries_used=retries_used,
            llm_provider=llm_provider,
            llm_model=llm_model,
            pipeline_meta=entry.get("pipeline_meta"),
            chart_spec=self._select_chart(clean_result, is_mutation=is_mutation),
            execution_succeeded=True,
        )
        if is_mutation and operation in DDL_OPERATIONS:
            invalidator = getattr(SchemaService, "invalidate_cache", None)
            if invalidator is not None:
                invalidator(database=database, user_id=user_id)
        self._record_history_safe(response, status="confirmed", user_id=user_id)
        return response

    def rerun_history_entry(self, entry_id: int, user_id: Optional[int] = None) -> dict:
        """Re-run a historical query entry through the full guardrailed pipeline."""
        entry = self.history_service.get_entry(entry_id, user_id=user_id)
        if entry is None:
            raise LookupError(f"History entry {entry_id} not found.")
        resolve_user_database(get_database, user_id)
        return self.process_question(entry["question"], user_id=user_id)

    def _record_history_safe(
        self,
        response: dict[str, Any],
        status: str,
        user_id: Optional[int] = None,
    ) -> None:
        """Persist a query outcome without blocking or failing the active response."""
        try:
            result = response.get("result")
            self.history_service.record_entry(
                user_id=user_id,
                question=response["question"],
                sql=response.get("sql"),
                safe=bool(response.get("safe", False)),
                status=status,
                risk_score=response.get("risk_score"),
                risk_level=response.get("risk_level"),
                row_count=result.get("row_count") if isinstance(result, dict) else None,
                rows_affected=result.get("rows_affected") if isinstance(result, dict) else None,
                execution_time_ms=result.get("execution_time_ms") if isinstance(result, dict) else None,
                retries_used=int(response.get("retries_used", 0)),
                answer=response.get("answer"),
                message=response.get("message"),
                result=result if isinstance(result, dict) else None,
            )
        except Exception as exc:
            logger.warning("Failed to persist query history entry: %s", exc)

    def _assess_sql(self, sql: str, schema: Any = None) -> dict[str, Any]:
        if hasattr(self.sql_safety_service, "assess_risk"):
            params = inspect.signature(self.sql_safety_service.assess_risk).parameters
            if "schema" in params:
                return self.sql_safety_service.assess_risk(sql, schema=schema)
            return self.sql_safety_service.assess_risk(sql)
        is_safe, message = self.sql_safety_service.validate(sql)
        return {
            "safe": is_safe,
            "message": message,
            "operation": "SELECT" if is_safe else "BLOCKED",
            "risk_score": 5 if is_safe else 100,
            "risk_level": "low" if is_safe else "blocked",
            "risk_reasons": [message],
        }

    def _get_llm_metadata(self) -> tuple[Optional[str], Optional[str]]:
        provider = getattr(self.llm_service, "last_provider", None)
        model = getattr(self.llm_service, "last_model", None)
        return (
            provider if isinstance(provider, str) else None,
            model if isinstance(model, str) else None,
        )

    def _store_confirmation(
        self,
        question: str,
        sql: str,
        assessment: dict[str, Any],
        estimated_rows_affected: Optional[int],
        user_id: Optional[int] = None,
        retries_used: int = 0,
        llm_provider: Optional[str] = None,
        llm_model: Optional[str] = None,
        pipeline_meta: Optional[dict[str, Any]] = None,
    ) -> str:
        token = secrets.token_urlsafe(24)
        now = time.monotonic()
        with self._lock:
            self._prune_expired_locked(now)
            self._pending_confirmations[token] = {
                "user_id": user_id,
                "question": question,
                "sql": sql,
                "assessment": assessment,
                "estimated_rows_affected": estimated_rows_affected,
                "retries_used": retries_used,
                "llm_provider": llm_provider,
                "llm_model": llm_model,
                "pipeline_meta": pipeline_meta,
                "expires_at": now + self.confirmation_ttl_seconds,
            }
        return token

    def _prune_expired_locked(self, now: float) -> None:
        expired = [k for k, v in self._pending_confirmations.items() if now > v["expires_at"]]
        for key in expired:
            self._pending_confirmations.pop(key, None)

    @staticmethod
    def _strip_internal_execution_keys(result: dict[str, Any]) -> dict[str, Any]:
        if "committed" not in result and "limit_exceeded" not in result:
            return result
        return {k: v for k, v in result.items() if k not in {"committed", "limit_exceeded"}}

    def _build_answer(
        self,
        question: str,
        sql: str,
        operation: str,
        result: dict[str, Any],
    ) -> Optional[str]:
        row_count = result.get("row_count", 0)
        rows_affected = result.get("rows_affected")

        if rows_affected is None and row_count == 0:
            return "No matching rows were found for your query."

        if rows_affected is not None and rows_affected == 0 and row_count == 0:
            return f"No rows were affected by the {operation} operation."

        result_preview: dict[str, Any] = {
            "columns": result.get("columns", []),
            "rows": result.get("rows", [])[:DEFAULT_MAX_PREVIEW_ROWS],
            "row_count": row_count,
            "truncated": result.get("truncated", False),
        }
        if rows_affected is not None:
            result_preview["rows_affected"] = rows_affected

        try:
            return self.llm_service.generate_answer(
                question=question,
                sql=sql,
                result_preview=result_preview,
            )
        except Exception as exc:
            logger.warning("Failed to generate natural-language answer: %s", exc)
            return None

    @staticmethod
    def _build_response(
        question: str,
        sql: Optional[str],
        safe: bool,
        message: str,
        assessment: dict[str, Any],
        result: Optional[dict[str, Any]] = None,
        answer: Optional[str] = None,
        requires_confirmation: bool = False,
        confirmation_token: Optional[str] = None,
        estimated_rows_affected: Optional[int] = None,
        retries_used: int = 0,
        llm_provider: Optional[str] = None,
        llm_model: Optional[str] = None,
        pipeline_meta: Optional[dict[str, Any]] = None,
        chart_spec: Optional[dict[str, Any]] = None,
        execution_succeeded: bool = False,
    ) -> dict[str, Any]:
        response: dict[str, Any] = {
            "question": question,
            "sql": sql,
            "safe": safe,
            "message": message,
            "result": result,
            "answer": answer,
            "risk_score": assessment.get("risk_score"),
            "risk_level": assessment.get("risk_level"),
            "risk_reasons": assessment.get("risk_reasons"),
            "requires_confirmation": requires_confirmation,
            "confirmation_token": confirmation_token,
            "estimated_rows_affected": estimated_rows_affected,
            "retries_used": retries_used,
            "llm_provider": llm_provider,
            "llm_model": llm_model,
        }
        if requires_confirmation:
            response["status"] = "pending_confirmation"

        if pipeline_meta:
            response["route"] = pipeline_meta.get("route")
            response["selected_tables"] = pipeline_meta.get("selected_tables")
            response["identifier_corrections"] = pipeline_meta.get("identifier_corrections") or []

            p1 = pipeline_meta.get("p1")
            if p1 is not None:
                trace = compute_confidence(
                    p1=p1,
                    p2=pipeline_meta.get("p2"),
                    execution_succeeded=execution_succeeded,
                    review_skipped=bool(pipeline_meta.get("review_skipped", True)),
                    route=pipeline_meta.get("route"),
                    selected_tables=pipeline_meta.get("selected_tables"),
                    repairs_used=retries_used,
                    veto_reasons=pipeline_meta.get("veto_reasons") or [],
                )
                response["confidence"] = trace["score"]
                response["confidence_label"] = trace["label"]
                response["confidence_trace"] = trace

        if chart_spec:
            response["chart_spec"] = chart_spec

        return response
