# Milestone 3 — Schema Introspection

# The purpose of this milestone is:
# Basewise should automatically discover what's inside the connected database.

import copy
import os
import threading
import time
from typing import Any, Optional


DEFAULT_SCHEMA_CACHE_TTL_SECONDS = 300

_schema_cache_lock = threading.Lock()
_schema_cache: dict[tuple[Any, ...], tuple[float, dict]] = {}


class SchemaService:
    """Handles database schema introspection with thread-safe TTL caching."""

    def __init__(
        self,
        database,
        cache_ttl_seconds: Optional[int] = None,
        user_id: Optional[int] = None,
    ):
        self.database = database
        self.user_id = user_id
        env_ttl = os.getenv("SCHEMA_CACHE_TTL_SECONDS")
        if cache_ttl_seconds is not None:
            self.cache_ttl_seconds = max(0, int(cache_ttl_seconds))
        elif env_ttl is not None and env_ttl.strip():
            self.cache_ttl_seconds = max(0, int(env_ttl))
        else:
            self.cache_ttl_seconds = DEFAULT_SCHEMA_CACHE_TTL_SECONDS

    def _cache_key(self) -> tuple[Any, ...]:
        conn = getattr(self.database, "connection", None)
        db_url = getattr(self.database, "database_url", None)
        return (self.user_id, id(self.database), id(conn), db_url)

    @classmethod
    def invalidate_cache(cls, database: Any = None, user_id: Optional[int] = None) -> None:
        """Clear cached schemas globally, by user_id, or for a specific database wrapper."""
        with _schema_cache_lock:
            if database is None and user_id is None:
                _schema_cache.clear()
                return
            target_db_id = id(database) if database is not None else None
            stale_keys = [
                key
                for key in _schema_cache
                if (user_id is not None and key[0] == user_id)
                or (target_db_id is not None and key[1] == target_db_id)
            ]
            for key in stale_keys:
                _schema_cache.pop(key, None)

    def _fetch_all(self, query: str, params: tuple | None = None) -> list:
        """Execute a read-only introspection query and cleanly end the transaction."""
        connection = self.database.connection
        try:
            with connection.cursor() as cursor:
                if params is not None:
                    cursor.execute(query, params)
                else:
                    cursor.execute(query)
                rows = cursor.fetchall()
            connection.commit()
            return rows
        except Exception:
            if connection:
                try:
                    connection.rollback()
                except Exception:
                    pass
            raise

    def get_tables(self, schema_name: str = "public"):
        """Return all base tables in the specified schema (defaults to 'public')."""

        query = """
        SELECT table_name
        FROM information_schema.tables
        WHERE table_schema = %s
        AND table_type = 'BASE TABLE'
        ORDER BY table_name;
        """

        rows = self._fetch_all(query, (schema_name,))

        return [row[0] for row in rows]

    def get_columns(self):
        """Return columns and data types for all public tables."""

        query = """
    SELECT
        table_name,
        column_name,
        data_type,
        is_nullable
    FROM information_schema.columns
    WHERE table_schema = 'public'
    ORDER BY table_name, ordinal_position;
    """

        rows = self._fetch_all(query)

        schema = {}

        for table_name, column_name, data_type, is_nullable in rows:
            if table_name not in schema:
                schema[table_name] = []

            schema[table_name].append({
                "name": column_name,
                "type": data_type,
                "nullable": is_nullable == "YES"
            })

        return schema

    def get_relationships(self):
        """Return primary key and foreign key relationships."""

        query = """
        SELECT
            tc.table_name,
            kcu.column_name,
            ccu.table_name AS referenced_table,
            ccu.column_name AS referenced_column
        FROM information_schema.table_constraints AS tc
        JOIN information_schema.key_column_usage AS kcu
            ON tc.constraint_name = kcu.constraint_name
            AND tc.table_schema = kcu.table_schema
        JOIN information_schema.constraint_column_usage AS ccu
            ON ccu.constraint_name = tc.constraint_name
            AND ccu.table_schema = tc.table_schema
        WHERE tc.constraint_type = 'FOREIGN KEY'
        AND tc.table_schema = 'public'
        ORDER BY tc.table_name, kcu.column_name;
        """

        rows = self._fetch_all(query)

        relationships = []

        for table, column, referenced_table, referenced_column in rows:
            relationships.append({
                "table": table,
                "column": column,
                "references_table": referenced_table,
                "references_column": referenced_column
            })

        return relationships

    def get_row_counts(self) -> dict[str, int]:
        """Return approximate live row counts per public table (fast pg_class estimate)."""

        query = """
        SELECT
            c.relname,
            GREATEST(c.reltuples, 0)::bigint
        FROM pg_class AS c
        JOIN pg_namespace AS n ON n.oid = c.relnamespace
        WHERE n.nspname = 'public'
        AND c.relkind = 'r';
        """

        rows = self._fetch_all(query)
        return {str(table_name): int(row_count) for table_name, row_count in rows}

    def get_schema(self, force_refresh: bool = False):
        """Return the complete database schema, using the TTL cache when valid."""
        key = self._cache_key()
        if not force_refresh and self.cache_ttl_seconds > 0:
            now = time.monotonic()
            with _schema_cache_lock:
                cached = _schema_cache.get(key)
                if cached is not None:
                    cached_at, cached_schema = cached
                    if (now - cached_at) < self.cache_ttl_seconds:
                        return copy.deepcopy(cached_schema)
                    _schema_cache.pop(key, None)

        tables = self.get_tables()
        columns = self.get_columns()
        relationships = self.get_relationships()
        schema = {
            "tables": {}
        }

        # Add tables and their columns
        for table in tables:
            schema["tables"][table] = {
                "columns": columns.get(table, []),
                "primary_keys": [],
                "foreign_keys": []
            }

        # Add foreign-key relationships
        for relationship in relationships:
            table = relationship["table"]

            if table in schema["tables"]:
                schema["tables"][table]["foreign_keys"].append({
                    "column": relationship["column"],
                    "references_table": relationship["references_table"],
                    "references_column": relationship["references_column"]
                })

        if self.cache_ttl_seconds > 0:
            with _schema_cache_lock:
                _schema_cache[self._cache_key()] = (time.monotonic(), copy.deepcopy(schema))

        return schema
