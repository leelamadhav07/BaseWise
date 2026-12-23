from datetime import date, datetime, time, timedelta
from decimal import Decimal
import math
import time as time_module
from typing import Any, Optional
from uuid import UUID

import psycopg2
from psycopg2._range import Range


DEFAULT_MAX_ROWS = 100
DEFAULT_STATEMENT_TIMEOUT_MS = 10000


def normalize_cell(value: Any) -> Any:
    """Convert a database cell value into a JSON-safe Python primitive."""
    if value is None or isinstance(value, (bool, int, str)):
        return value

    if isinstance(value, float):
        if math.isnan(value):
            return "NaN"
        if math.isinf(value):
            return "Infinity" if value > 0 else "-Infinity"
        return value

    if isinstance(value, Decimal):
        return str(value)

    if isinstance(value, (datetime, date, time)):
        return value.isoformat()

    if isinstance(value, timedelta):
        return str(value)

    if isinstance(value, UUID):
        return str(value)

    if isinstance(value, memoryview):
        value = value.tobytes()

    if isinstance(value, (bytes, bytearray)):
        raw_bytes = bytes(value)
        try:
            return raw_bytes.decode("utf-8")
        except UnicodeDecodeError:
            return f"0x{raw_bytes.hex()}"

    if isinstance(value, Range):
        return str(value)

    if isinstance(value, (list, tuple)):
        return [normalize_cell(item) for item in value]

    if isinstance(value, dict):
        return {str(key): normalize_cell(val) for key, val in value.items()}

    return str(value)


class SQLExecutionError(Exception):
    """Raised when query execution against the database fails."""
    pass


class SQLExecutionService:
    """Handles guardrailed execution of validated SQL queries and DML dry-runs."""

    def __init__(
        self,
        max_rows: int = DEFAULT_MAX_ROWS,
        statement_timeout_ms: int = DEFAULT_STATEMENT_TIMEOUT_MS,
    ):
        self.max_rows = max_rows
        self.statement_timeout_ms = statement_timeout_ms

    def execute(
        self,
        database,
        sql: str,
        max_rows: Optional[int] = None,
        statement_timeout_ms: Optional[int] = None,
        is_mutation: bool = False,
        dry_run: bool = False,
        max_commit_rows: Optional[int] = None,
    ) -> dict:
        """
        Execute a validated SQL query against the connected database.
        Supports transactional dry-runs (`dry_run=True`) and blast-radius caps
        (`max_commit_rows`) that roll back before modifying persisted data.
        """
        effective_max_rows = self.max_rows if max_rows is None else max_rows
        if isinstance(effective_max_rows, bool) or not isinstance(effective_max_rows, int) or effective_max_rows <= 0:
            raise ValueError("max_rows must be a positive integer.")

        effective_timeout_ms = (
            self.statement_timeout_ms
            if statement_timeout_ms is None
            else statement_timeout_ms
        )
        if isinstance(effective_timeout_ms, bool) or not isinstance(effective_timeout_ms, int) or effective_timeout_ms < 0:
            raise ValueError("statement_timeout_ms must be a non-negative integer.")

        if max_commit_rows is not None and (
            isinstance(max_commit_rows, bool) or not isinstance(max_commit_rows, int) or max_commit_rows < 0
        ):
            raise ValueError("max_commit_rows must be a non-negative integer.")

        if not database.is_connected():
            database.connect()

        connection = database.connection
        if not connection:
            raise SQLExecutionError("Database connection is not available.")

        is_oauth_adapter = getattr(database, "connection_mode", None) == "oauth"
        if not is_oauth_adapter and (dry_run or max_commit_rows is not None) and getattr(connection, "autocommit", False):
            raise SQLExecutionError("Transactional mode (autocommit=False) is required for guarded DML execution.")

        cursor = None
        start_time = time_module.perf_counter()
        try:
            cursor = connection.cursor()
            if effective_timeout_ms > 0 and not is_oauth_adapter:
                cursor.execute(f"SET LOCAL statement_timeout = {effective_timeout_ms}")
            if is_oauth_adapter and dry_run:
                statement = sql.strip().rstrip(";")
                cursor.execute(f"BEGIN; {statement}; ROLLBACK;")
            else:
                cursor.execute(sql)

            if cursor.description is not None:
                columns = [desc[0] for desc in cursor.description]
                raw_rows = cursor.fetchmany(effective_max_rows + 1)
                truncated = len(raw_rows) > effective_max_rows
                if truncated:
                    raw_rows = raw_rows[:effective_max_rows]
                rows = [[normalize_cell(cell) for cell in row] for row in raw_rows]
            else:
                columns = []
                rows = []
                truncated = False

            raw_rowcount = getattr(cursor, "rowcount", None)
            if is_mutation:
                rows_affected = (
                    raw_rowcount
                    if isinstance(raw_rowcount, int) and not isinstance(raw_rowcount, bool) and raw_rowcount >= 0
                    else len(rows)
                )
            else:
                rows_affected = None

            limit_exceeded = (
                not dry_run
                and max_commit_rows is not None
                and rows_affected is not None
                and rows_affected > max_commit_rows
            )

            if dry_run or limit_exceeded:
                connection.rollback()
            else:
                # Commit transaction to release locks and persist approved mutations
                connection.commit()

            execution_time_ms = round((time_module.perf_counter() - start_time) * 1000, 2)

            payload: dict[str, Any] = {
                "columns": columns,
                "rows": rows,
                "row_count": len(rows),
                "truncated": truncated,
                "execution_time_ms": execution_time_ms,
            }
            if is_mutation:
                payload["rows_affected"] = rows_affected
                if dry_run or limit_exceeded:
                    payload["committed"] = False
                    payload["limit_exceeded"] = limit_exceeded
            return payload
        except psycopg2.Error as e:
            if connection:
                try:
                    connection.rollback()
                except Exception:
                    pass
            err_msg = getattr(e, "pgerror", None) or str(e)
            raise SQLExecutionError(f"Database error executing query: {err_msg.strip()}") from e
        except Exception as e:
            if connection:
                try:
                    connection.rollback()
                except Exception:
                    pass
            raise SQLExecutionError(f"Failed to execute query: {str(e).strip()}") from e
        finally:
            if cursor:
                try:
                    cursor.close()
                except Exception:
                    pass
