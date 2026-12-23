import csv
from datetime import datetime, timezone
import io
import json
import os
from pathlib import Path
import threading
from typing import Any, Literal, Optional, Union

from app.core.app_state_db import AppStateDatabase, resolve_app_state_database
from app.services.llm_service import (
    DEFAULT_MAX_CELL_CHARS,
    DEFAULT_MAX_PREVIEW_ROWS,
    _truncate_cell,
)


DEFAULT_HISTORY_DB_PATH = (
    Path(__file__).resolve().parents[2] / "data" / "basewise_history.db"
)


def history_schema_statements(is_postgres: bool) -> list[str]:
    """Return dialect-specific DDL for the query_history table."""
    if is_postgres:
        return [
            """
            CREATE TABLE IF NOT EXISTS query_history (
                id BIGSERIAL PRIMARY KEY,
                user_id BIGINT,
                question TEXT NOT NULL,
                sql TEXT,
                safe BOOLEAN NOT NULL,
                status TEXT NOT NULL,
                risk_score INTEGER,
                risk_level TEXT,
                row_count INTEGER,
                rows_affected INTEGER,
                execution_time_ms DOUBLE PRECISION,
                retries_used INTEGER NOT NULL DEFAULT 0,
                answer TEXT,
                message TEXT,
                result_preview_json TEXT,
                created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
            );
            """
        ]
    return [
        """
        CREATE TABLE IF NOT EXISTS query_history (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER,
            question TEXT NOT NULL,
            sql TEXT,
            safe INTEGER NOT NULL,
            status TEXT NOT NULL,
            risk_score INTEGER,
            risk_level TEXT,
            row_count INTEGER,
            rows_affected INTEGER,
            execution_time_ms REAL,
            retries_used INTEGER NOT NULL DEFAULT 0,
            answer TEXT,
            message TEXT,
            result_preview_json TEXT,
            created_at TEXT NOT NULL
        );
        """
    ]


def _escape_like(value: str) -> str:
    """Escape SQL LIKE wildcards so user search terms match literally."""
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def sanitize_csv_cell(value: Any) -> Any:
    """Neutralize CSV formula injection for string cells starting with =, +, -, or @."""
    if value is None:
        return ""
    if isinstance(value, str) and value.startswith(("=", "+", "-", "@")):
        return f"'{value}"
    return value


def _build_capped_preview_json(result: Optional[dict[str, Any]]) -> Optional[str]:
    """Serialize a bounded preview (<= 20 rows, <= 200 chars/cell) for SQLite storage."""
    if not result:
        return None

    columns = list(result.get("columns", []))
    raw_rows = list(result.get("rows", []))
    row_count = result.get("row_count", len(raw_rows))
    truncated = bool(result.get("truncated", False)) or len(raw_rows) > DEFAULT_MAX_PREVIEW_ROWS

    capped_rows = [
        [_truncate_cell(cell, DEFAULT_MAX_CELL_CHARS) for cell in row]
        for row in raw_rows[:DEFAULT_MAX_PREVIEW_ROWS]
    ]
    preview: dict[str, Any] = {
        "columns": columns,
        "rows": capped_rows,
        "row_count": row_count,
        "truncated": truncated,
    }
    if result.get("rows_affected") is not None:
        preview["rows_affected"] = result.get("rows_affected")
    if result.get("execution_time_ms") is not None:
        preview["execution_time_ms"] = result.get("execution_time_ms")

    return json.dumps(preview, ensure_ascii=False, default=str)


class HistoryService:
    """Thread-safe repository for persisted Basewise query history.

    Uses PostgreSQL when APP_DATABASE_URL is configured, otherwise SQLite.
    """

    def __init__(self, db_path: Optional[Union[str, Path]] = None):
        explicit_sqlite = db_path is not None
        env_path = os.getenv("HISTORY_DB_PATH")
        resolved = db_path if db_path is not None else (env_path or DEFAULT_HISTORY_DB_PATH)
        self.db_path = Path(resolved)
        self._app_db: AppStateDatabase = resolve_app_state_database(
            self.db_path,
            explicit_sqlite=explicit_sqlite,
        )
        self._lock = threading.Lock()
        self._ensure_schema()

    def _connect(self) -> Any:
        return self._app_db.connect()

    def _ensure_schema(self) -> None:
        with self._lock:
            conn = self._connect()
            try:
                with conn:
                    for statement in history_schema_statements(self._app_db.is_postgres):
                        conn.execute(statement)

                    if self._app_db.is_postgres:
                        columns = conn.execute(
                            """
                            SELECT column_name
                            FROM information_schema.columns
                            WHERE table_name = 'query_history';
                            """
                        ).fetchall()
                        existing_columns = {row["column_name"] for row in columns}
                    else:
                        columns = conn.execute("PRAGMA table_info(query_history);").fetchall()
                        existing_columns = {row["name"] for row in columns}

                    if "user_id" not in existing_columns:
                        conn.execute("ALTER TABLE query_history ADD COLUMN user_id INTEGER;")
                    if "retries_used" not in existing_columns:
                        conn.execute(
                            "ALTER TABLE query_history ADD COLUMN retries_used INTEGER NOT NULL DEFAULT 0;"
                        )
                    conn.execute(
                        """
                        CREATE INDEX IF NOT EXISTS idx_query_history_created_at
                        ON query_history (created_at DESC, id DESC);
                        """
                    )
                    conn.execute(
                        """
                        CREATE INDEX IF NOT EXISTS idx_query_history_user_created_at
                        ON query_history (user_id, created_at DESC, id DESC);
                        """
                    )
                    conn.execute(
                        """
                        CREATE INDEX IF NOT EXISTS idx_query_history_status
                        ON query_history (status);
                        """
                    )
            finally:
                conn.close()

    def record_entry(
        self,
        *,
        question: str,
        sql: Optional[str],
        safe: bool,
        status: str,
        user_id: Optional[int] = None,
        risk_score: Optional[int] = None,
        risk_level: Optional[str] = None,
        row_count: Optional[int] = None,
        rows_affected: Optional[int] = None,
        execution_time_ms: Optional[float] = None,
        retries_used: int = 0,
        answer: Optional[str] = None,
        message: Optional[str] = None,
        result: Optional[dict[str, Any]] = None,
    ) -> dict[str, Any]:
        """Persist a query outcome entry safely using parameterized SQL."""
        created_at = datetime.now(timezone.utc).isoformat()
        preview_json = _build_capped_preview_json(result)

        insert_sql = """
            INSERT INTO query_history (
                user_id,
                question,
                sql,
                safe,
                status,
                risk_score,
                risk_level,
                row_count,
                rows_affected,
                execution_time_ms,
                retries_used,
                answer,
                message,
                result_preview_json,
                created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """
        if self._app_db.is_postgres:
            insert_sql += " RETURNING id;"

        with self._lock:
            conn = self._connect()
            try:
                with conn:
                    cursor = conn.execute(
                        insert_sql,
                        (
                            user_id,
                            question,
                            sql,
                            bool(safe),
                            status,
                            risk_score,
                            risk_level,
                            row_count,
                            rows_affected,
                            execution_time_ms,
                            int(retries_used),
                            answer,
                            message,
                            preview_json,
                            created_at,
                        ),
                    )
                    if self._app_db.is_postgres:
                        inserted = cursor.fetchone()
                        entry_id = int(inserted["id"])
                    else:
                        entry_id = int(cursor.lastrowid)
                row = conn.execute(
                    "SELECT * FROM query_history WHERE id = ?;",
                    (entry_id,),
                ).fetchone()
            finally:
                conn.close()

        return self._row_to_detail(row)

    def list_entries(
        self,
        limit: int = 20,
        offset: int = 0,
        search: Optional[str] = None,
        status: Optional[str] = None,
        user_id: Optional[int] = None,
    ) -> dict[str, Any]:
        """Return paginated query history summaries matching optional filters."""
        clamped_limit = max(1, min(int(limit), 100))
        clamped_offset = max(0, int(offset))

        where_clauses: list[str] = []
        params: list[Any] = []

        if user_id is not None:
            where_clauses.append("user_id = ?")
            params.append(user_id)

        if status is not None and status.strip():
            where_clauses.append("status = ?")
            params.append(status.strip())

        if search is not None and search.strip():
            escaped = _escape_like(search.strip())
            pattern = f"%{escaped}%"
            where_clauses.append(
                "(question LIKE ? ESCAPE '\\' OR COALESCE(sql, '') LIKE ? ESCAPE '\\' "
                "OR COALESCE(answer, '') LIKE ? ESCAPE '\\')"
            )
            params.extend([pattern, pattern, pattern])

        where_sql = f"WHERE {' AND '.join(where_clauses)}" if where_clauses else ""

        conn = self._connect()
        try:
            total_row = conn.execute(
                f"SELECT COUNT(*) AS total FROM query_history {where_sql};",
                params,
            ).fetchone()
            total = int(total_row["total"]) if total_row is not None else 0

            rows = conn.execute(
                f"""
                SELECT
                    id,
                    user_id,
                    question,
                    sql,
                    safe,
                    status,
                    risk_score,
                    risk_level,
                    row_count,
                    rows_affected,
                    execution_time_ms,
                    retries_used,
                    answer,
                    message,
                    created_at
                FROM query_history
                {where_sql}
                ORDER BY created_at DESC, id DESC
                LIMIT ? OFFSET ?;
                """,
                [*params, clamped_limit, clamped_offset],
            ).fetchall()
        finally:
            conn.close()

        items = [self._row_to_summary(row) for row in rows]
        has_more = (clamped_offset + len(items)) < total
        return {
            "items": items,
            "total": total,
            "limit": clamped_limit,
            "offset": clamped_offset,
            "has_more": has_more,
        }

    def get_entry(
        self,
        entry_id: int,
        user_id: Optional[int] = None,
    ) -> Optional[dict[str, Any]]:
        """Fetch a single history entry with its parsed result preview."""
        conn = self._connect()
        try:
            if user_id is not None:
                row = conn.execute(
                    "SELECT * FROM query_history WHERE id = ? AND user_id = ?;",
                    (entry_id, user_id),
                ).fetchone()
            else:
                row = conn.execute(
                    "SELECT * FROM query_history WHERE id = ?;",
                    (entry_id,),
                ).fetchone()
        finally:
            conn.close()

        if row is None:
            return None
        return self._row_to_detail(row)

    def delete_entry(
        self,
        entry_id: int,
        user_id: Optional[int] = None,
    ) -> bool:
        """Delete a single history entry by ID; returns True if deleted."""
        with self._lock:
            conn = self._connect()
            try:
                with conn:
                    if user_id is not None:
                        cursor = conn.execute(
                            "DELETE FROM query_history WHERE id = ? AND user_id = ?;",
                            (entry_id, user_id),
                        )
                    else:
                        cursor = conn.execute(
                            "DELETE FROM query_history WHERE id = ?;",
                            (entry_id,),
                        )
                    return cursor.rowcount > 0
            finally:
                conn.close()

    def list_recent_successful_context(
        self,
        user_id: int,
        limit: int = 3,
    ) -> list[dict[str, str]]:
        """Return up to the last `limit` successful (question, sql) turns for a user."""
        clamped_limit = max(1, min(int(limit), 3))
        conn = self._connect()
        try:
            rows = conn.execute(
                """
                SELECT question, sql
                FROM query_history
                WHERE user_id = ?
                  AND safe = 1
                  AND status IN ('executed', 'confirmed')
                  AND sql IS NOT NULL
                ORDER BY created_at DESC, id DESC
                LIMIT ?;
                """,
                (user_id, clamped_limit),
            ).fetchall()
        finally:
            conn.close()

        return [
            {"question": row["question"], "sql": row["sql"]}
            for row in reversed(rows)
        ]

    def export_entry_data(
        self,
        entry_id: int,
        export_format: Literal["csv", "json"] = "csv",
        user_id: Optional[int] = None,
    ) -> tuple[str, str, str]:
        """Serialize a user-owned history entry's saved preview to safe CSV or JSON."""
        entry = self.get_entry(entry_id, user_id=user_id)
        if entry is None:
            raise LookupError(f"History entry {entry_id} not found.")

        preview = entry.get("result_preview")
        if not preview or not preview.get("rows"):
            raise ValueError("History entry has no saved result rows to export.")

        columns = list(preview.get("columns", []))
        rows = list(preview.get("rows", []))

        if export_format == "csv":
            buffer = io.StringIO(newline="")
            writer = csv.writer(buffer)
            if columns:
                writer.writerow([sanitize_csv_cell(col) for col in columns])
            for row in rows:
                writer.writerow([sanitize_csv_cell(cell) for cell in row])
            return (
                buffer.getvalue(),
                "text/csv; charset=utf-8",
                f"basewise_query_{entry_id}.csv",
            )

        payload = {
            "question": entry["question"],
            "sql": entry["sql"],
            "columns": columns,
            "rows": rows,
            "row_count": preview.get("row_count", len(rows)),
            "exported_at": datetime.now(timezone.utc).isoformat(),
        }
        return (
            json.dumps(payload, ensure_ascii=False, indent=2),
            "application/json",
            f"basewise_query_{entry_id}.json",
        )

    @staticmethod
    def _row_to_summary(row: Any) -> dict[str, Any]:
        return {
            "id": row["id"],
            "user_id": row["user_id"],
            "question": row["question"],
            "sql": row["sql"],
            "safe": bool(row["safe"]),
            "status": row["status"],
            "risk_score": row["risk_score"],
            "risk_level": row["risk_level"],
            "row_count": row["row_count"],
            "rows_affected": row["rows_affected"],
            "execution_time_ms": row["execution_time_ms"],
            "retries_used": row["retries_used"] if "retries_used" in row.keys() else 0,
            "answer": row["answer"],
            "message": row["message"],
            "created_at": row["created_at"],
        }

    @classmethod
    def _row_to_detail(cls, row: Any) -> dict[str, Any]:
        detail = cls._row_to_summary(row)
        raw_preview = row["result_preview_json"]
        detail["result_preview"] = json.loads(raw_preview) if raw_preview else None
        return detail
