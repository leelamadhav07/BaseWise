from datetime import datetime, timedelta, timezone
import hashlib
import logging
import os
from pathlib import Path
import secrets
import threading
from typing import Any, Optional, Union

import jwt
from pwdlib import PasswordHash

from app.core.app_state_db import (
    AppStateDatabase,
    AppStateIntegrityError,
    resolve_app_state_database,
)


logger = logging.getLogger(__name__)

DEFAULT_AUTH_DB_PATH = (
    Path(__file__).resolve().parents[2] / "data" / "basewise_history.db"
)
DEFAULT_ACCESS_TOKEN_EXPIRE_MINUTES = 15
DEFAULT_REFRESH_TOKEN_EXPIRE_DAYS = 7
JWT_ALGORITHM = "HS256"

_password_hasher = PasswordHash.recommended()
DUMMY_HASH = _password_hasher.hash("DummyPassword!123")


class DuplicateEmailError(ValueError):
    """Raised when registering an email address that already exists."""


class InvalidCredentialsError(Exception):
    """Raised when login credentials or current password verification fail."""


class InactiveUserError(Exception):
    """Raised when an inactive user attempts to authenticate or refresh."""


class InvalidTokenError(Exception):
    """Raised when a JWT or refresh token is invalid, expired, or revoked."""


def validate_password_policy(password: str) -> str:
    """Enforce >= 8 chars with at least 1 uppercase, 1 lowercase, and 1 digit."""
    if len(password) < 8:
        raise ValueError("Password must be at least 8 characters long.")
    if not any(ch.isupper() for ch in password):
        raise ValueError("Password must contain at least one uppercase letter.")
    if not any(ch.islower() for ch in password):
        raise ValueError("Password must contain at least one lowercase letter.")
    if not any(ch.isdigit() for ch in password):
        raise ValueError("Password must contain at least one digit.")
    return password


def _hash_token(raw_token: str) -> str:
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def _resolve_jwt_secret(explicit_secret: Optional[str] = None) -> str:
    env_val = os.getenv("ENVIRONMENT", "").strip().lower()
    app_env_val = os.getenv("APP_ENV", "").strip().lower()
    app_env = "production" if (env_val == "production" or app_env_val == "production") else (env_val or app_env_val or "development")
    secret = explicit_secret if explicit_secret is not None else os.getenv("JWT_SECRET_KEY", "")
    if app_env == "production":
        if (
            not secret
            or len(secret) < 32
            or secret.strip().lower()
            in {
                "replace_with_at_least_32_character_random_secret_key",
                "changeme",
                "secret",
                "your-secret-key",
            }
        ):
            raise RuntimeError(
                "JWT_SECRET_KEY must be configured with at least 32 characters when ENVIRONMENT=production."
            )
        return secret

    if not secret or len(secret) < 32:
        logger.warning(
            "JWT_SECRET_KEY is missing or shorter than 32 characters in '%s' mode; "
            "generating an ephemeral runtime secret.",
            app_env,
        )
        return secrets.token_urlsafe(32)
    return secret


def auth_schema_statements(is_postgres: bool) -> list[str]:
    """Return dialect-specific DDL for the users and refresh_tokens tables."""
    if is_postgres:
        return [
            """
            CREATE TABLE IF NOT EXISTS users (
                id BIGSERIAL PRIMARY KEY,
                email TEXT UNIQUE NOT NULL,
                full_name TEXT NOT NULL,
                hashed_password TEXT NOT NULL,
                role TEXT NOT NULL DEFAULT 'analyst',
                is_active BOOLEAN NOT NULL DEFAULT TRUE,
                created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
                updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
            );
            """,
            """
            CREATE TABLE IF NOT EXISTS refresh_tokens (
                id BIGSERIAL PRIMARY KEY,
                user_id BIGINT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                token_hash TEXT UNIQUE NOT NULL,
                family_id TEXT NOT NULL,
                expires_at TIMESTAMPTZ NOT NULL,
                revoked BOOLEAN NOT NULL DEFAULT FALSE,
                created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
            );
            """,
        ]
    return [
        """
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            email TEXT UNIQUE NOT NULL,
            full_name TEXT NOT NULL,
            hashed_password TEXT NOT NULL,
            role TEXT NOT NULL DEFAULT 'analyst',
            is_active INTEGER NOT NULL DEFAULT 1,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        """,
        """
        CREATE TABLE IF NOT EXISTS refresh_tokens (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            token_hash TEXT UNIQUE NOT NULL,
            family_id TEXT NOT NULL,
            expires_at TEXT NOT NULL,
            revoked INTEGER NOT NULL DEFAULT 0,
            created_at TEXT NOT NULL
        );
        """,
    ]


class AuthService:
    """Thread-safe user & refresh-token repository with Argon2id and PyJWT.

    Uses PostgreSQL when APP_DATABASE_URL is configured, otherwise SQLite.
    """

    def __init__(
        self,
        db_path: Optional[Union[str, Path]] = None,
        secret_key: Optional[str] = None,
        access_token_expire_minutes: Optional[int] = None,
        refresh_token_expire_days: Optional[int] = None,
    ):
        explicit_sqlite = db_path is not None
        env_path = os.getenv("AUTH_DB_PATH") or os.getenv("HISTORY_DB_PATH")
        resolved = db_path if db_path is not None else (env_path or DEFAULT_AUTH_DB_PATH)
        self.db_path = Path(resolved)
        self._app_db: AppStateDatabase = resolve_app_state_database(
            self.db_path,
            explicit_sqlite=explicit_sqlite,
        )
        self.secret_key = _resolve_jwt_secret(secret_key)
        self.access_token_expire_minutes = (
            access_token_expire_minutes
            if access_token_expire_minutes is not None
            else int(os.getenv("JWT_ACCESS_TOKEN_EXPIRE_MINUTES", DEFAULT_ACCESS_TOKEN_EXPIRE_MINUTES))
        )
        self.refresh_token_expire_days = (
            refresh_token_expire_days
            if refresh_token_expire_days is not None
            else int(os.getenv("JWT_REFRESH_TOKEN_EXPIRE_DAYS", DEFAULT_REFRESH_TOKEN_EXPIRE_DAYS))
        )
        self._lock = threading.Lock()
        self._ensure_schema()

    def _connect(self) -> Any:
        return self._app_db.connect()

    def _ensure_schema(self) -> None:
        statements = auth_schema_statements(self._app_db.is_postgres) + [
            """
            CREATE INDEX IF NOT EXISTS idx_refresh_tokens_user_id
            ON refresh_tokens (user_id);
            """,
            """
            CREATE INDEX IF NOT EXISTS idx_refresh_tokens_family_id
            ON refresh_tokens (family_id);
            """,
        ]
        with self._lock:
            conn = self._connect()
            try:
                with conn:
                    for statement in statements:
                        conn.execute(statement)
            finally:
                conn.close()

    def register_user(
        self,
        *,
        email: str,
        full_name: str,
        password: str,
        role: str = "analyst",
    ) -> dict[str, Any]:
        normalized_email = email.strip().lower()
        clean_name = full_name.strip()
        if not normalized_email or "@" not in normalized_email:
            raise ValueError("A valid email address is required.")
        if not clean_name:
            raise ValueError("Full name is required.")
        validate_password_policy(password)

        hashed_pw = _password_hasher.hash(password)
        now_iso = datetime.now(timezone.utc).isoformat()

        insert_sql = """
            INSERT INTO users (
                email,
                full_name,
                hashed_password,
                role,
                is_active,
                created_at,
                updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?)
        """
        if self._app_db.is_postgres:
            insert_sql += " RETURNING id;"

        with self._lock:
            conn = self._connect()
            try:
                try:
                    with conn:
                        cursor = conn.execute(
                            insert_sql,
                            (
                                normalized_email,
                                clean_name,
                                hashed_pw,
                                role,
                                True,
                                now_iso,
                                now_iso,
                            ),
                        )
                        if self._app_db.is_postgres:
                            inserted = cursor.fetchone()
                            user_id = int(inserted["id"])
                        else:
                            user_id = int(cursor.lastrowid)
                except AppStateIntegrityError as exc:
                    raise DuplicateEmailError("An account with this email already exists.") from exc

                row = conn.execute(
                    "SELECT * FROM users WHERE id = ?;",
                    (user_id,),
                ).fetchone()
            finally:
                conn.close()

        return self._row_to_user(row)

    def authenticate_user(self, email: str, password: str) -> dict[str, Any]:
        normalized_email = email.strip().lower()
        conn = self._connect()
        try:
            row = conn.execute(
                "SELECT * FROM users WHERE email = ?;",
                (normalized_email,),
            ).fetchone()
        finally:
            conn.close()

        if row is None:
            # Constant-time mitigation against email enumeration
            _password_hasher.verify(password, DUMMY_HASH)
            raise InvalidCredentialsError("Invalid email or password.")

        if not _password_hasher.verify(password, row["hashed_password"]):
            raise InvalidCredentialsError("Invalid email or password.")

        if not bool(row["is_active"]):
            raise InactiveUserError("User account is inactive.")

        return self._row_to_user(row)

    def get_user_by_id(self, user_id: int) -> Optional[dict[str, Any]]:
        conn = self._connect()
        try:
            row = conn.execute(
                "SELECT * FROM users WHERE id = ?;",
                (user_id,),
            ).fetchone()
        finally:
            conn.close()
        return self._row_to_user(row) if row is not None else None

    def set_user_active(self, user_id: int, is_active: bool) -> bool:
        now_iso = datetime.now(timezone.utc).isoformat()
        with self._lock:
            conn = self._connect()
            try:
                with conn:
                    cursor = conn.execute(
                        "UPDATE users SET is_active = ?, updated_at = ? WHERE id = ?;",
                        (bool(is_active), now_iso, user_id),
                    )
                    return cursor.rowcount > 0
            finally:
                conn.close()

    def create_access_token(self, user: dict[str, Any]) -> str:
        now = datetime.now(timezone.utc)
        expires = now + timedelta(minutes=self.access_token_expire_minutes)
        payload = {
            "sub": str(user["id"]),
            "email": user["email"],
            "role": user["role"],
            "type": "access",
            "iat": now,
            "exp": expires,
        }
        return jwt.encode(payload, self.secret_key, algorithm=JWT_ALGORITHM)

    def decode_access_token(self, token: str) -> dict[str, Any]:
        try:
            payload = jwt.decode(
                token,
                self.secret_key,
                algorithms=[JWT_ALGORITHM],
                options={"require": ["sub", "exp", "type"]},
            )
        except jwt.PyJWTError as exc:
            raise InvalidTokenError("Invalid or expired access token.") from exc

        if payload.get("type") != "access":
            raise InvalidTokenError("Invalid token type.")

        try:
            user_id = int(payload["sub"])
        except (TypeError, ValueError) as exc:
            raise InvalidTokenError("Invalid token subject.") from exc

        payload["user_id"] = user_id
        return payload

    def issue_token_pair(
        self,
        user: dict[str, Any],
        family_id: Optional[str] = None,
    ) -> dict[str, Any]:
        raw_refresh = secrets.token_urlsafe(48)
        token_hash = _hash_token(raw_refresh)
        family = family_id or secrets.token_urlsafe(16)
        now = datetime.now(timezone.utc)
        expires_at = (now + timedelta(days=self.refresh_token_expire_days)).isoformat()
        created_at = now.isoformat()

        with self._lock:
            conn = self._connect()
            try:
                with conn:
                    conn.execute(
                        """
                        INSERT INTO refresh_tokens (
                            user_id,
                            token_hash,
                            family_id,
                            expires_at,
                            revoked,
                            created_at
                        ) VALUES (?, ?, ?, ?, ?, ?);
                        """,
                        (user["id"], token_hash, family, expires_at, False, created_at),
                    )
            finally:
                conn.close()

        access_token = self.create_access_token(user)
        return {
            "access_token": access_token,
            "refresh_token": raw_refresh,
            "token_type": "bearer",
            "expires_in": self.access_token_expire_minutes * 60,
            "user": user,
        }

    def refresh_tokens(self, raw_refresh_token: str) -> dict[str, Any]:
        if not raw_refresh_token or not raw_refresh_token.strip():
            raise InvalidTokenError("Refresh token is required.")

        token_hash = _hash_token(raw_refresh_token)
        now = datetime.now(timezone.utc)

        with self._lock:
            conn = self._connect()
            try:
                token_row = conn.execute(
                    "SELECT * FROM refresh_tokens WHERE token_hash = ?;",
                    (token_hash,),
                ).fetchone()

                if token_row is None:
                    raise InvalidTokenError("Invalid refresh token.")

                family_id = token_row["family_id"]

                # Reuse detection: revoked refresh token presented again revokes entire family
                if bool(token_row["revoked"]):
                    with conn:
                        conn.execute(
                            "UPDATE refresh_tokens SET revoked = ? WHERE family_id = ?;",
                            (True, family_id),
                        )
                    raise InvalidTokenError("Refresh token reuse detected; session revoked.")

                expires_at = datetime.fromisoformat(token_row["expires_at"])
                if expires_at <= now:
                    with conn:
                        conn.execute(
                            "UPDATE refresh_tokens SET revoked = ? WHERE id = ?;",
                            (True, token_row["id"]),
                        )
                    raise InvalidTokenError("Refresh token has expired.")

                user_row = conn.execute(
                    "SELECT * FROM users WHERE id = ?;",
                    (token_row["user_id"],),
                ).fetchone()
                if user_row is None:
                    with conn:
                        conn.execute(
                            "UPDATE refresh_tokens SET revoked = ? WHERE family_id = ?;",
                            (True, family_id),
                        )
                    raise InvalidTokenError("User account not found.")

                user = self._row_to_user(user_row)
                if not user["is_active"]:
                    with conn:
                        conn.execute(
                            "UPDATE refresh_tokens SET revoked = ? WHERE family_id = ?;",
                            (True, family_id),
                        )
                    raise InactiveUserError("User account is inactive.")

                # Single-use rotation inside transaction
                new_raw_refresh = secrets.token_urlsafe(48)
                new_token_hash = _hash_token(new_raw_refresh)
                new_expires_at = (now + timedelta(days=self.refresh_token_expire_days)).isoformat()
                now_iso = now.isoformat()

                with conn:
                    conn.execute(
                        "UPDATE refresh_tokens SET revoked = 1 WHERE id = ?;",
                        (token_row["id"],),
                    )
                    conn.execute(
                        """
                        INSERT INTO refresh_tokens (
                            user_id,
                            token_hash,
                            family_id,
                            expires_at,
                            revoked,
                            created_at
                        ) VALUES (?, ?, ?, ?, ?, ?);
                        """,
                        (user["id"], new_token_hash, family_id, new_expires_at, False, now_iso),
                    )
            finally:
                conn.close()

        access_token = self.create_access_token(user)
        return {
            "access_token": access_token,
            "refresh_token": new_raw_refresh,
            "token_type": "bearer",
            "expires_in": self.access_token_expire_minutes * 60,
            "user": user,
        }

    def revoke_refresh_token(self, raw_refresh_token: str) -> Optional[int]:
        if not raw_refresh_token or not raw_refresh_token.strip():
            return None
        token_hash = _hash_token(raw_refresh_token)
        with self._lock:
            conn = self._connect()
            try:
                row = conn.execute(
                    "SELECT user_id FROM refresh_tokens WHERE token_hash = ?;",
                    (token_hash,),
                ).fetchone()
                with conn:
                    conn.execute(
                        "UPDATE refresh_tokens SET revoked = ? WHERE token_hash = ?;",
                        (True, token_hash),
                    )
                return int(row["user_id"]) if row is not None else None
            finally:
                conn.close()

    def change_password(
        self,
        *,
        user_id: int,
        current_password: str,
        new_password: str,
    ) -> None:
        validate_password_policy(new_password)
        now_iso = datetime.now(timezone.utc).isoformat()

        with self._lock:
            conn = self._connect()
            try:
                row = conn.execute(
                    "SELECT * FROM users WHERE id = ?;",
                    (user_id,),
                ).fetchone()
                if row is None:
                    raise InvalidCredentialsError("User account not found.")
                if not _password_hasher.verify(current_password, row["hashed_password"]):
                    raise InvalidCredentialsError("Current password is incorrect.")

                new_hash = _password_hasher.hash(new_password)
                with conn:
                    conn.execute(
                        "UPDATE users SET hashed_password = ?, updated_at = ? WHERE id = ?;",
                        (new_hash, now_iso, user_id),
                    )
                    conn.execute(
                        "UPDATE refresh_tokens SET revoked = ? WHERE user_id = ?;",
                        (True, user_id),
                    )
            finally:
                conn.close()

    def upsert_oauth_user(
        self,
        *,
        email: str,
        full_name: str,
        provider: str,
    ) -> dict[str, Any]:
        """Find or provision a user authenticated via an OAuth 2.0 identity provider."""
        normalized_email = (email or "").strip().lower()
        if not normalized_email or "@" not in normalized_email:
            raise ValueError(f"OAuth provider '{provider}' did not return a valid email address.")
        clean_name = (full_name or "").strip() or normalized_email.split("@", 1)[0]
        now_iso = datetime.now(timezone.utc).isoformat()

        with self._lock:
            conn = self._connect()
            try:
                existing = conn.execute(
                    "SELECT * FROM users WHERE email = ?;",
                    (normalized_email,),
                ).fetchone()
                if existing is not None:
                    user = self._row_to_user(existing)
                    if not user["is_active"]:
                        raise InactiveUserError("User account is inactive.")
                    return user

                random_pw = f"OAuth!{secrets.token_urlsafe(32)}"
                pw_hash = _password_hasher.hash(random_pw)
                with conn:
                    if conn.is_postgres:
                        row = conn.execute(
                            """
                            INSERT INTO users (
                                email, full_name, hashed_password, role, is_active, created_at, updated_at
                            ) VALUES (?, ?, ?, 'analyst', TRUE, ?, ?)
                            RETURNING *;
                            """,
                            (normalized_email, clean_name[:120], pw_hash, now_iso, now_iso),
                        ).fetchone()
                    else:
                        cursor = conn.execute(
                            """
                            INSERT INTO users (
                                email, full_name, hashed_password, role, is_active, created_at, updated_at
                            ) VALUES (?, ?, ?, 'analyst', 1, ?, ?);
                            """,
                            (normalized_email, clean_name[:120], pw_hash, now_iso, now_iso),
                        )
                        row = conn.execute(
                            "SELECT * FROM users WHERE id = ?;",
                            (cursor.lastrowid,),
                        ).fetchone()
                return self._row_to_user(row)
            finally:
                conn.close()

    @staticmethod
    def _row_to_user(row: Any) -> dict[str, Any]:
        return {
            "id": row["id"],
            "email": row["email"],
            "full_name": row["full_name"],
            "role": row["role"],
            "is_active": bool(row["is_active"]),
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
        }
