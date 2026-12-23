"""Passwordless Supabase Management API database adapter.

Implements the same minimal connection/cursor interface as ``basewise.database.Database``
so ``DatabaseManager``, ``SchemaService``, ``SQLExecutionService``, and ``QueryService``
can run queries against a user's Supabase project using their OAuth bearer token
without ever requesting or storing a plaintext PostgreSQL password.
"""

import json
import logging
import re
import threading
from typing import Any, Callable, Optional
from urllib.error import HTTPError, URLError
from urllib.request import Request as UrlRequest, urlopen

from app.core.config import sanitize_log_message
from basewise.database import DatabaseAuthenticationError, DatabaseConnectionError


logger = logging.getLogger(__name__)

_SUPABASE_API_BASE = "https://api.supabase.com/v1"
_USER_AGENT = "BaseWise-OAuth/1.0"
_READ_PREFIX_RE = re.compile(r"^\s*(?:SELECT|WITH|SHOW|EXPLAIN|VALUES|TABLE)\b", re.IGNORECASE)
_SET_TIMEOUT_RE = re.compile(r"^\s*SET\s+LOCAL\s+statement_timeout\b", re.IGNORECASE)
_WRITE_KEYWORDS_RE = re.compile(
    r"^\s*(?:INSERT|UPDATE|DELETE|CREATE|ALTER|DROP|TRUNCATE|GRANT|REVOKE)\b",
    re.IGNORECASE,
)


def _format_sql_params(sql: str, params: Optional[tuple[Any, ...]]) -> str:
    """Safely substitute ``%s`` placeholders with PostgreSQL-escaped literals."""
    if not params:
        return sql
    values = iter(params)

    def _replace(_match: re.Match[str]) -> str:
        try:
            val = next(values)
        except StopIteration:
            return "%s"
        if val is None:
            return "NULL"
        if isinstance(val, bool):
            return "TRUE" if val else "FALSE"
        if isinstance(val, (int, float)):
            return str(val)
        escaped = str(val).replace("'", "''")
        return f"'{escaped}'"

    return re.sub(r"%s", _replace, sql)


def _extract_error_detail(exc: Exception) -> str:
    if isinstance(exc, HTTPError):
        message = ""
        try:
            raw = exc.read().decode("utf-8", errors="replace").strip()
            if raw:
                parsed = json.loads(raw)
                if isinstance(parsed, dict):
                    message = str(
                        parsed.get("message")
                        or parsed.get("error_description")
                        or parsed.get("error")
                        or ""
                    ).strip()
                else:
                    message = raw[:200]
        except Exception:
            message = ""
        safe = sanitize_log_message(message)[:240]
        return f"HTTP {exc.code}" + (f": {safe}" if safe else "")
    return type(exc).__name__


class _SupabaseCursor:
    """Minimal DB-API-like cursor backed by Supabase Management API HTTP calls."""

    def __init__(self, conn: "_SupabaseConnection"):
        self._conn = conn
        self.description: Optional[list[tuple[Any, ...]]] = None
        self._rows: list[tuple[Any, ...]] = []
        self._index: int = 0
        self.rowcount: int = -1

    def __enter__(self) -> "_SupabaseCursor":
        return self

    def __exit__(self, *args: Any) -> bool:
        self.close()
        return False

    def execute(self, sql: str, params: Optional[tuple[Any, ...]] = None) -> None:
        cleaned = (sql or "").strip()
        if not cleaned or _SET_TIMEOUT_RE.match(cleaned):
            self.description = None
            self._rows = []
            self._index = 0
            self.rowcount = 0
            return

        if cleaned.upper() == "SELECT 1":
            self.description = [("?column?", None, None, None, None, None, None)]
            self._rows = [(1,)]
            self._index = 0
            self.rowcount = 1
            return

        formatted = _format_sql_params(cleaned, params)
        is_write = bool(_WRITE_KEYWORDS_RE.match(formatted))
        use_read_only = bool(_READ_PREFIX_RE.match(formatted)) and not is_write

        rows = self._conn._db.run_sql(formatted, read_only=use_read_only)
        self._index = 0

        if isinstance(rows, list) and rows and isinstance(rows[0], dict):
            columns: list[str] = []
            seen: set[str] = set()
            for row in rows:
                for key in row.keys():
                    if key not in seen:
                        seen.add(key)
                        columns.append(str(key))
            self.description = [(col, None, None, None, None, None, None) for col in columns]
            self._rows = [tuple(row.get(col) for col in columns) for row in rows]
            self.rowcount = len(self._rows)
        elif isinstance(rows, list):
            self.description = None
            self._rows = []
            self.rowcount = len(rows)
        else:
            self.description = None
            self._rows = []
            self.rowcount = 0

    def fetchall(self) -> list[tuple[Any, ...]]:
        remaining = self._rows[self._index :]
        self._index = len(self._rows)
        return remaining

    def fetchmany(self, size: int = 1) -> list[tuple[Any, ...]]:
        if size <= 0:
            return []
        chunk = self._rows[self._index : self._index + size]
        self._index += len(chunk)
        return chunk

    def fetchone(self) -> Optional[tuple[Any, ...]]:
        if self._index >= len(self._rows):
            return None
        row = self._rows[self._index]
        self._index += 1
        return row

    def close(self) -> None:
        self._rows = []
        self.description = None


class _SupabaseConnection:
    """Minimal DB-API-like connection wrapper over Supabase Management API."""

    def __init__(self, db: "SupabaseManagementDatabase"):
        self._db = db
        self.closed = 0
        self.autocommit = False

    def cursor(self) -> _SupabaseCursor:
        return _SupabaseCursor(self)

    def commit(self) -> None:
        return None

    def rollback(self) -> None:
        return None

    def close(self) -> None:
        self.closed = 1


class SupabaseManagementDatabase:
    """Passwordless Supabase database handle backed by the Management API."""

    provider = "supabase"
    connection_mode = "oauth"
    database_url: Optional[str] = None

    def __init__(
        self,
        *,
        project_ref: str,
        project_name: str,
        get_token: Callable[[], Optional[str]],
        refresh_token_fn: Optional[Callable[[], Optional[str]]] = None,
    ):
        self.project_ref = project_ref.strip().lower()
        self.display_name = project_name.strip() or self.project_ref
        self._get_token = get_token
        self._refresh_token_fn = refresh_token_fn
        self._lock = threading.Lock()
        self.connection: Optional[_SupabaseConnection] = None

    def connect(self) -> _SupabaseConnection:
        token = self._get_token()
        if not token and self._refresh_token_fn is not None:
            token = self._refresh_token_fn()
        if not token:
            raise DatabaseAuthenticationError(
                "Supabase OAuth session expired. Please reconnect Supabase."
            )
        conn = _SupabaseConnection(self)
        with self._lock:
            self.connection = conn
        return conn

    def is_connected(self) -> bool:
        with self._lock:
            conn = self.connection
        return bool(conn is not None and conn.closed == 0)

    def close(self) -> None:
        with self._lock:
            conn = self.connection
            self.connection = None
        if conn is not None:
            conn.close()

    def _http_query(self, endpoint: str, token: str, sql: str) -> Any:
        payload = json.dumps({"query": sql}).encode("utf-8")
        req = UrlRequest(
            f"{_SUPABASE_API_BASE}{endpoint}",
            data=payload,
            headers={
                "Authorization": f"Bearer {token}",
                "Content-Type": "application/json",
                "Accept": "application/json",
                "User-Agent": _USER_AGENT,
            },
            method="POST",
        )
        with urlopen(req, timeout=20) as resp:
            raw = resp.read().decode("utf-8").strip()
            return json.loads(raw) if raw else []

    def run_sql(self, sql: str, *, read_only: bool = True) -> Any:
        token = self._get_token()
        if not token and self._refresh_token_fn is not None:
            token = self._refresh_token_fn()
        if not token:
            raise DatabaseAuthenticationError(
                "Supabase OAuth session expired. Please reconnect Supabase."
            )

        primary_endpoint = (
            f"/projects/{self.project_ref}/database/query/read-only"
            if read_only
            else f"/projects/{self.project_ref}/database/query"
        )

        refreshed_once = False
        while True:
            try:
                return self._http_query(primary_endpoint, token, sql)
            except HTTPError as exc:
                if exc.code == 401 and not refreshed_once and self._refresh_token_fn is not None:
                    refreshed_once = True
                    new_token = self._refresh_token_fn()
                    if new_token:
                        token = new_token
                        continue
                    raise DatabaseAuthenticationError(
                        "Supabase OAuth session expired. Please reconnect Supabase."
                    ) from exc

                detail = _extract_error_detail(exc)
                if exc.code == 403 and not read_only and "scope" in detail.lower():
                    raise DatabaseConnectionError(
                        "Write queries require the 'database:write' scope in your Supabase OAuth App settings."
                    ) from exc
                if exc.code == 403 and read_only and "scope" in detail.lower():
                    raise DatabaseConnectionError(
                        "Read queries require the 'database:read' scope in your Supabase OAuth App settings."
                    ) from exc
                if exc.code == 400 and "not accessible" in detail.lower():
                    raise DatabaseConnectionError(
                        "This Supabase project's database is paused or temporarily unreachable. "
                        "Open your Supabase Dashboard to restore or wait for it to finish starting up, then try again."
                    ) from exc
                logger.warning("Supabase query failed on %s: %s", self.project_ref, detail)
                raise DatabaseConnectionError(f"Supabase query error ({detail}).") from exc
            except (URLError, TimeoutError, ValueError) as exc:
                detail = _extract_error_detail(exc)
                logger.warning("Supabase query error on %s: %s", self.project_ref, detail)
                raise DatabaseConnectionError(f"Failed to query Supabase ({detail}).") from exc
