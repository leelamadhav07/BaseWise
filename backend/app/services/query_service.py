import inspect
import logging
import os
from pathlib import Path
import re
import secrets
import threading
import time
from typing import Any, Optional

from app.dependencies.database import get_database, resolve_user_database
from app.services.history_service import DEFAULT_HISTORY_DB_PATH, HistoryService
from app.services.schema_service import SchemaService
from app.services.llm_service import (
    DEFAULT_MAX_PREVIEW_ROWS,
    DDL_ERROR_MESSAGE,
    LLMService,
    _is_ddl_intent,
)
from app.services.sql_safety_service import SQLSafetyService
from app.services.sql_execution_service import SQLExecutionService, SQLExecutionError


logger = logging.getLogger(__name__)

DEFAULT_AUTO_EXECUTE_MAX_RISK = 40
DEFAULT_MAX_AUTO_ROWS = 50
DEFAULT_CONFIRMATION_TTL_SECONDS = 300
DEFAULT_MAX_SQL_RETRIES = 2
DML_OPERATIONS = {"INSERT", "UPDATE", "DELETE"}

_DB_URL_RE = re.compile(r"postgres(?:ql)?://[^\s\"']+", re.IGNORECASE)
_SECRET_KV_RE = re.compile(r"(password|passwd|secret|api_key)\s*=\s*[^\s,;]+", re.IGNORECASE)

_default_history_lock = threading.Lock()
_default_history_service: Optional[HistoryService] = None
_default_history_path: Optional[Path] = None


def _sanitize_db_error(error_text: str) -> str:
    """Remove connection URLs and credential substrings before sending DB errors to LLM."""
    cleaned = _DB_URL_RE.sub("[REDACTED_DB_URL]", error_text)
    cleaned = _SECRET_KV_RE.sub(r"\1=[REDACTED]", cleaned)
    return cleaned.strip()[:500]


def get_default_history_service() -> HistoryService:
    """Return a shared HistoryService instance scoped to the active HISTORY_DB_PATH."""
    global _default_history_service, _default_history_path
    target_path = Path(os.getenv("HISTORY_DB_PATH") or DEFAULT_HISTORY_DB_PATH)
    with _default_history_lock:
        if _default_history_service is None or _default_history_path != target_path:
            _default_history_service = HistoryService(db_path=target_path)
            _default_history_path = target_path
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
    ):
        self.llm_service = llm_service or LLMService()
        self.sql_safety_service = sql_safety_service or SQLSafetyService()
        self.sql_execution_service = sql_execution_service or SQLExecutionService()
        self.history_service = (
            history_service if history_service is not None else get_default_history_service()
        )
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

        # Gate DDL/natural-language schema-altering requests at the service layer,
        # before any LLM call, so mocked LLMs cannot bypass the safety policy.
        if _is_ddl_intent(question):
            raise ValueError(DDL_ERROR_MESSAGE)

        schema_service = (
            SchemaService(database, user_id=user_id)
            if "user_id" in inspect.signature(SchemaService).parameters
            else SchemaService(database)
        )
        schema = schema_service.get_schema()

        conversation_context = self._get_user_context(user_id=user_id, use_context=use_context)
        if conversation_context:
            current_sql = self.llm_service.generate_sql(
                question=question,
                schema=schema,
                conversation_context=conversation_context,
            )
        else:
            current_sql = self.llm_service.generate_sql(
                question=question,
                schema=schema,
            )

        llm_provider, llm_model = self._get_llm_metadata()
        retries_used = 0

        while True:
            assessment = self._assess_sql(current_sql)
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
                )
                self._record_history_safe(response, status="blocked", user_id=user_id)
                return response

            operation = assessment["operation"]
            is_mutation = operation in DML_OPERATIONS
            risk_score = assessment["risk_score"]

            # High/medium-risk mutations (> auto_execute_max_risk) require a dry-run and confirmation
            if risk_score > self.auto_execute_max_risk:
                try:
                    dry_result = self.sql_execution_service.execute(
                        database,
                        current_sql,
                        is_mutation=True,
                        dry_run=True,
                    )
                except SQLExecutionError as e:
                    repaired = self._attempt_sql_repair(
                        question=question,
                        schema=schema,
                        failed_sql=current_sql,
                        error=e,
                        retries_used=retries_used,
                    )
                    if repaired is not None:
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
                    )
                    self._record_history_safe(response, status="error", user_id=user_id)
                    return response

                estimated_rows = int(dry_result.get("rows_affected") or 0)
                token = self._store_confirmation(
                    question=question,
                    sql=current_sql,
                    assessment=assessment,
                    estimated_rows_affected=estimated_rows,
                    user_id=user_id,
                    retries_used=retries_used,
                    llm_provider=llm_provider,
                    llm_model=llm_model,
                )
                prompt_msg = (
                    f"Confirmation required before executing {operation} "
                    f"(risk level: {assessment['risk_level']}, score: {risk_score}). "
                    f"Dry-run estimated {estimated_rows} row(s) affected."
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
                )
                if repaired is not None:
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
            )
            self._record_history_safe(response, status="executed", user_id=user_id)
            return response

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
    ) -> Optional[str]:
        if retries_used >= self.max_sql_retries:
            return None
        if not hasattr(self.llm_service, "fix_sql"):
            return None
        sanitized_error = _sanitize_db_error(str(error))
        try:
            repaired_sql = self.llm_service.fix_sql(
                question=question,
                schema=schema,
                failed_sql=failed_sql,
                db_error=sanitized_error,
            )
            return (
                repaired_sql
                if isinstance(repaired_sql, str) and repaired_sql.strip()
                else None
            )
        except Exception as exc:
            logger.warning("SQL self-correction attempt failed: %s", exc)
            return None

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
        is_mutation = operation in DML_OPERATIONS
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
            response = self._build_response(
                question=question,
                sql=sql,
                safe=True,
                message=str(e),
                assessment=assessment,
                estimated_rows_affected=entry["estimated_rows_affected"],
                retries_used=retries_used,
                llm_provider=llm_provider,
                llm_model=llm_model,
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
        )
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

    def _assess_sql(self, sql: str) -> dict[str, Any]:
        if hasattr(self.sql_safety_service, "assess_risk"):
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
        estimated_rows_affected: int,
        user_id: Optional[int] = None,
        retries_used: int = 0,
        llm_provider: Optional[str] = None,
        llm_model: Optional[str] = None,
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
        sql: str,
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
    ) -> dict[str, Any]:
        return {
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
