"""Dialect-aware access to BaseWise's internal app state.

Uses PostgreSQL (``APP_DATABASE_URL``) for users, refresh tokens, and query
history in production, and transparently falls back to SQLite for local
development and tests when ``APP_DATABASE_URL`` is unset.

This repository is ONLY for internal app state. User workspace databases are
resolved exclusively through ``DatabaseManager`` and never inherit these URLs.
"""

from datetime import date, datetime, time
from decimal import Decimal
import os
from pathlib import Path
import re
import sqlite3
import threading
from typing import Any, Optional, Sequence, Union

import psycopg2
from psycopg2.extras import RealDictCursor
from psycopg2.pool import ThreadedConnectionPool


DEFAULT_POOL_MIN_CONN = 1
DEFAULT_POOL_MAX_CONN = 10

_pool_lock = threading.Lock()
_connection_pools: dict[str, ThreadedConnectionPool] = {}


class AppStateIntegrityError(Exception):
    """Raised for constraint violations on either the SQLite or PostgreSQL backend."""


def get_app_database_url() -> Optional[str]:
    """Return the configured internal app-state PostgreSQL URL, if any."""
    value = (os.getenv("APP_DATABASE_URL") or "").strip()
    return value or None


def is_postgres_app_state() -> bool:
    """True when internal app state should be stored in PostgreSQL."""
    return get_app_database_url() is not None


def ensure_sslmode(database_url: str) -> str:
    """Append ``sslmode=require`` unless the URL already specifies an sslmode."""
    if not database_url:
        return database_url
    if re.search(r"[?&]sslmode=", database_url, re.IGNORECASE):
        return database_url
    separator = "&" if "?" in database_url else "?"
    return f"{database_url}{separator}sslmode=require"


def translate_sql(sql: str, for_postgres: bool = True) -> str:
    """Convert ``?`` placeholders to psycopg2 ``%s`` and escape literal ``%``.

    Placeholders inside single-quoted string literals are left untouched.
    """
    if not for_postgres:
        return sql

    output: list[str] = []
    in_string = False
    index = 0
    while index < len(sql):
        char = sql[index]
        if char == "'":
            output.append(char)
            if in_string and index + 1 < len(sql) and sql[index + 1] == "'":
                output.append("'")
                index += 2
                continue
            in_string = not in_string
        elif char == "?" and not in_string:
            output.append("%s")
        elif char == "%":
            output.append("%%")
        else:
            output.append(char)
        index += 1
    return "".join(output)


def _normalize_value(value: Any) -> Any:
    if isinstance(value, (datetime, date, time)):
        return value.isoformat()
    if isinstance(value, Decimal):
        return float(value)
    return value


def _normalize_row(row: Any) -> Optional[dict[str, Any]]:
    if row is None:
        return None
    if isinstance(row, sqlite3.Row):
        data = {key: row[key] for key in row.keys()}
    elif isinstance(row, dict):
        data = dict(row)
    elif isinstance(row, tuple) and hasattr(row, "_fields"):
        data = dict(row._asdict())
    else:
        data = {"value": row}
    return {key: _normalize_value(value) for key, value in data.items()}


class AppStateCursor:
    """Small cursor wrapper exposing named rows and ``lastrowid``."""

    def __init__(self, cursor: Any, lastrowid: Optional[int] = None):
        self._cursor = cursor
        self.lastrowid = lastrowid

    @property
    def rowcount(self) -> int:
        return int(self._cursor.rowcount)

    def fetchone(self) -> Optional[dict[str, Any]]:
        return _normalize_row(self._cursor.fetchone())

    def fetchall(self) -> list[dict[str, Any]]:
        rows = self._cursor.fetchall()
        return [normalized for row in rows if (normalized := _normalize_row(row)) is not None]

    def __iter__(self):
        return iter(self.fetchall())


class AppStateConnection:
    """Adapter over a SQLite connection or a pooled psycopg2 connection."""

    def __init__(
        self,
        raw_connection: Any,
        is_postgres: bool,
        pool: Optional[ThreadedConnectionPool] = None,
    ):
        self._raw = raw_connection
        self.is_postgres = is_postgres
        self._pool = pool

    def execute(self, sql: str, params: Optional[Sequence[Any]] = None) -> AppStateCursor:
        try:
            if self.is_postgres:
                cursor = self._raw.cursor(cursor_factory=RealDictCursor)
                cursor.execute(
                    translate_sql(sql, for_postgres=True),
                    tuple(params) if params else None,
                )
                return AppStateCursor(cursor)
            cursor = self._raw.execute(sql, tuple(params) if params else ())
            return AppStateCursor(cursor, lastrowid=getattr(cursor, "lastrowid", None))
        except sqlite3.IntegrityError as exc:
            raise AppStateIntegrityError(str(exc)) from exc
        except psycopg2.IntegrityError as exc:
            raise AppStateIntegrityError(str(exc)) from exc

    def commit(self) -> None:
        self._raw.commit()

    def rollback(self) -> None:
        self._raw.rollback()

    def __enter__(self) -> "AppStateConnection":
        return self

    def __exit__(self, exc_type, exc, tb) -> bool:
        if exc_type is None:
            self._raw.commit()
        else:
            self._raw.rollback()
        return False

    def close(self) -> None:
        if self._pool is not None:
            try:
                self._raw.rollback()
            except Exception:
                pass
            self._pool.putconn(self._raw)
        else:
            self._raw.close()


def _get_connection_pool(database_url: str) -> ThreadedConnectionPool:
    normalized_url = ensure_sslmode(database_url)
    with _pool_lock:
        pool = _connection_pools.get(normalized_url)
        if pool is None:
            pool = ThreadedConnectionPool(
                DEFAULT_POOL_MIN_CONN,
                DEFAULT_POOL_MAX_CONN,
                dsn=normalized_url,
            )
            _connection_pools[normalized_url] = pool
        return pool


def reset_app_state_pools() -> None:
    """Close all cached connection pools (used by tests and shutdown hooks)."""
    with _pool_lock:
        pools = list(_connection_pools.values())
        _connection_pools.clear()
    for pool in pools:
        try:
            pool.closeall()
        except Exception:
            pass


class AppStateDatabase:
    """Connection factory for internal app state (PostgreSQL or SQLite)."""

    def __init__(
        self,
        sqlite_path: Union[str, Path],
        database_url: Optional[str] = None,
    ):
        self.sqlite_path = Path(sqlite_path)
        self.database_url = database_url

    @property
    def is_postgres(self) -> bool:
        return bool(self.database_url)

    @property
    def dialect(self) -> str:
        return "postgres" if self.is_postgres else "sqlite"

    def connect(self) -> AppStateConnection:
        if self.is_postgres:
            pool = _get_connection_pool(self.database_url or "")
            return AppStateConnection(pool.getconn(), is_postgres=True, pool=pool)

        self.sqlite_path.parent.mkdir(parents=True, exist_ok=True)
        connection = sqlite3.connect(
            str(self.sqlite_path),
            timeout=5.0,
            check_same_thread=False,
        )
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys=ON;")
        connection.execute("PRAGMA journal_mode=WAL;")
        connection.execute("PRAGMA synchronous=NORMAL;")
        return AppStateConnection(connection, is_postgres=False)


def resolve_app_state_database(
    sqlite_path: Union[str, Path],
    *,
    explicit_sqlite: bool = False,
) -> AppStateDatabase:
    """Build the app-state database, honoring APP_DATABASE_URL unless SQLite was explicit."""
    database_url = None if explicit_sqlite else get_app_database_url()
    return AppStateDatabase(sqlite_path=sqlite_path, database_url=database_url)
