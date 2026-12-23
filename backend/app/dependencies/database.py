import inspect
import re
import threading
from typing import Any, Callable, Optional
from urllib.parse import quote, unquote, urlparse

from app.services.schema_service import SchemaService
from basewise.database import Database, DatabaseError


NO_ACTIVE_DATABASE_MESSAGE = (
    "No active database connected. Connect a PostgreSQL database before running or re-running queries."
)

_HOST_PORT_RE = re.compile(r"^(\[[^\]]+\]|[A-Za-z0-9._-]+)(?::(\d{1,5}))?$")


class NoActiveDatabaseError(ValueError):
    """Raised when a user has not explicitly connected a PostgreSQL database."""


def validate_and_normalize_postgres_url(database_url: Optional[str]) -> str:
    """
    Validate a PostgreSQL connection URI and safely percent-encode unencoded
    special characters (such as '@' in passwords) without altering already-valid URIs.
    """
    if not database_url:
        raise ValueError("Database URL is required. Connect a PostgreSQL database first.")

    cleaned = database_url.strip().strip("'\"")
    if not cleaned or cleaned.lower() in {"string", "null", "none"}:
        raise ValueError("Database URL is required. Please provide a valid PostgreSQL connection string.")

    if "://" not in cleaned:
        raise ValueError(
            "Invalid PostgreSQL connection URL. Expected format: postgresql://user:password@host:port/dbname"
        )

    scheme, rest = cleaned.split("://", 1)
    if scheme.lower() not in {"postgresql", "postgres"}:
        raise ValueError("Database URL scheme must be 'postgresql://' or 'postgres://'.")

    authority, sep, path_and_query = rest.partition("/")
    if not authority or "@" not in authority:
        raise ValueError(
            "Invalid PostgreSQL connection URL. Expected credentials and host separated by '@'."
        )

    # rpartition('@') cleanly isolates host[:port] even when password contains raw '@'
    userinfo, _, hostport = authority.rpartition("@")
    host_match = _HOST_PORT_RE.match(hostport)
    if not host_match:
        raise ValueError(
            "Invalid PostgreSQL host or port in connection URL. "
            "If your password contains special characters like '@', URL-encode '@' as '%40'."
        )

    port_str = host_match.group(2)
    if port_str is not None:
        port_num = int(port_str)
        if port_num < 1 or port_num > 65535:
            raise ValueError("Invalid port number in PostgreSQL connection URL.")

    if ":" in userinfo:
        username, _, password = userinfo.partition(":")
        if not username:
            raise ValueError("Database username is missing in connection URL.")
        # Percent-encode reserved authority characters (such as unencoded '@' or '#') in password
        if any(ch in password for ch in ("@", "#", "?", "/", " ")):
            encoded_password = quote(unquote(password), safe="")
            userinfo = f"{username}:{encoded_password}"

    normalized_path = f"/{path_and_query}" if sep else ""
    return f"{scheme.lower()}://{userinfo}@{hostport}{normalized_path}"


class DatabaseManager:
    """Thread-safe manager isolating active Database connections strictly per user_id."""

    def __init__(self):
        self._lock = threading.Lock()
        self._connections: dict[int, Database] = {}
        self._urls: dict[int, str] = {}

    def connect(self, user_id: int, database_url: str) -> Database:
        normalized_url = validate_and_normalize_postgres_url(database_url)

        # Close any existing connection for this user before creating the new one
        self.disconnect(user_id)

        db = Database(normalized_url)
        db.connect()

        with self._lock:
            self._connections[user_id] = db
            self._urls[user_id] = normalized_url

        return db

    def connect_adapter(self, user_id: int, adapter: Any) -> Any:
        """Register an already-configured database adapter (e.g., Supabase OAuth)."""
        self.disconnect(user_id)
        adapter.connect()
        with self._lock:
            self._connections[user_id] = adapter
            self._urls.pop(user_id, None)
        return adapter

    def get_database(self, user_id: Optional[int] = None) -> Database:
        if user_id is None:
            raise NoActiveDatabaseError(NO_ACTIVE_DATABASE_MESSAGE)

        with self._lock:
            db = self._connections.get(user_id)

        if db is None:
            raise NoActiveDatabaseError(NO_ACTIVE_DATABASE_MESSAGE)

        if not db.is_connected():
            db.connect()

        return db

    def disconnect(self, user_id: Optional[int]) -> None:
        if user_id is None:
            return
        with self._lock:
            db = self._connections.pop(user_id, None)
            self._urls.pop(user_id, None)

        SchemaService.invalidate_cache(database=db, user_id=user_id)
        if db is not None:
            db.close()

    def is_connected(self, user_id: Optional[int]) -> bool:
        if user_id is None:
            return False
        with self._lock:
            db = self._connections.get(user_id)
        return bool(db is not None and db.is_connected())

    def reset(self) -> None:
        with self._lock:
            conns = list(self._connections.values())
            self._connections.clear()
            self._urls.clear()
        SchemaService.invalidate_cache()
        for db in conns:
            db.close()


database_manager = DatabaseManager()


def resolve_user_database(getter: Callable[..., Database], user_id: Optional[int]) -> Database:
    """Invoke `get_database` passing `user_id` when supported (preserving zero-arg test mocks)."""
    sig = inspect.signature(getter)
    if len(sig.parameters) == 0:
        return getter()
    return getter(user_id=user_id)


def get_database(user_id: Optional[int] = None) -> Database:
    return database_manager.get_database(user_id=user_id)


def connect_user_database(
    database_url: Optional[str] = None,
    user_id: Optional[int] = None,
) -> Database:
    if user_id is None:
        raise ValueError("Authenticated user_id is required to connect a database.")
    if not database_url:
        raise ValueError("Database URL is required. Connect a PostgreSQL database first.")
    return database_manager.connect(user_id=user_id, database_url=database_url)


def disconnect_user_database(user_id: Optional[int] = None) -> None:
    """Close the active database connection and invalidate cached schema metadata for a user."""
    database_manager.disconnect(user_id=user_id)


def _describe_connection(database: Any) -> dict[str, Optional[str]]:
    """Return non-sensitive connection metadata (never credentials or URIs)."""
    provider = getattr(database, "provider", None)
    mode = getattr(database, "connection_mode", None)
    display_name = getattr(database, "display_name", None)
    if provider == "supabase" and mode == "oauth":
        return {
            "host": None,
            "database": display_name or "Supabase",
            "provider": "supabase",
            "mode": "oauth",
        }

    raw_url = getattr(database, "database_url", None)
    if not raw_url:
        return {"host": None, "database": display_name, "provider": "postgresql", "mode": "direct"}
    try:
        parsed = urlparse(str(raw_url))
    except Exception:
        return {"host": None, "database": None, "provider": "postgresql", "mode": "direct"}
    host = parsed.hostname or None
    database_name = (parsed.path or "").lstrip("/") or None
    inferred_provider = (
        "supabase"
        if host and ("supabase.co" in host.lower() or "supabase.com" in host.lower())
        else "postgresql"
    )
    return {
        "host": host,
        "database": database_name,
        "provider": inferred_provider,
        "mode": "direct",
    }


def get_database_status(user_id: Optional[int] = None) -> dict[str, Any]:
    """Return non-sensitive connection status for the authenticated user's database.

    Never returns credentials or the full connection URI.
    """
    try:
        database = database_manager.get_database(user_id=user_id)
        if getattr(database, "connection_mode", None) != "oauth":
            with database.connection.cursor() as cursor:
                cursor.execute("SELECT 1")
                rows = cursor.fetchall()
            if not rows:
                raise DatabaseError("SELECT 1 returned no rows.")
            try:
                database.connection.rollback()
            except Exception:
                pass
        meta = _describe_connection(database)
        return {"connected": True, **meta}
    except Exception:
        # Connection is stale or dead; clean it up so the next request starts fresh.
        try:
            database_manager.disconnect(user_id=user_id)
        except Exception:
            pass
        return {
            "connected": False,
            "host": None,
            "database": None,
            "provider": None,
            "mode": None,
        }
