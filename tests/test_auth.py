from datetime import datetime, timedelta, timezone
import hashlib
import sqlite3
from unittest.mock import MagicMock

from fastapi.testclient import TestClient
import jwt
import pytest

from app.dependencies.auth import SlidingWindowRateLimiter, get_auth_rate_limiter, get_auth_service
from app.dependencies.database import database_manager
from app.main import app
from app.routers.history import get_history_service
from app.routers.query import get_query_service
from app.services import query_service as query_service_module
from app.services.auth_service import AuthService, JWT_ALGORITHM
from app.services.history_service import HistoryService
from app.services.query_service import QueryService
from app.services.sql_execution_service import SQLExecutionService
from app.services.sql_safety_service import SQLSafetyService


class _FakeCursor:
    def __init__(self, description=None, rows=None, rowcount: int = -1):
        self.description = description
        self._rows = list(rows or [])
        self.rowcount = rowcount

    def execute(self, sql):
        pass

    def fetchmany(self, size):
        return self._rows[:size]

    def close(self):
        pass


class _FakeConnection:
    def __init__(self, cursor):
        self._cursor = cursor
        self.autocommit = False
        self.commits = 0
        self.rollbacks = 0

    def cursor(self):
        return self._cursor

    def commit(self):
        self.commits += 1

    def rollback(self):
        self.rollbacks += 1


class _FakeDatabase:
    def __init__(self, connection):
        self.connection = connection

    def is_connected(self):
        return True

    def close(self):
        pass


@pytest.fixture
def client():
    try:
        yield TestClient(app)
    finally:
        app.dependency_overrides.clear()


def _register_and_login(client: TestClient, email: str, password: str = "StrongPass1", full_name: str = "User"):
    reg = client.post(
        "/auth/register",
        json={"email": email, "full_name": full_name, "password": password},
    )
    assert reg.status_code == 201
    login = client.post(
        "/auth/login",
        json={"email": email, "password": password},
    )
    assert login.status_code == 200
    return reg.json(), login.json()


def test_production_requires_strong_jwt_secret(monkeypatch, tmp_path):
    db_file = tmp_path / "prod_auth.db"
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.delenv("JWT_SECRET_KEY", raising=False)
    with pytest.raises(RuntimeError, match="JWT_SECRET_KEY"):
        AuthService(db_path=db_file)

    monkeypatch.setenv("JWT_SECRET_KEY", "too-short-secret")
    with pytest.raises(RuntimeError, match="JWT_SECRET_KEY"):
        AuthService(db_path=db_file)

    monkeypatch.setenv("JWT_SECRET_KEY", "a" * 32)
    svc = AuthService(db_path=db_file)
    assert svc.secret_key == "a" * 32


@pytest.mark.parametrize(
    "weak_password",
    [
        "Short1A",       # < 8 chars
        "alllowercase1", # no uppercase
        "ALLUPPERCASE1", # no lowercase
        "NoDigitsHere",  # no digit
    ],
)
def test_register_rejects_weak_passwords(client, weak_password):
    resp = client.post(
        "/auth/register",
        json={
            "email": "alice@example.com",
            "full_name": "Alice",
            "password": weak_password,
        },
    )
    assert resp.status_code == 422


def test_register_normalizes_email_excludes_hash_and_rejects_duplicates(client, tmp_path):
    auth_svc = AuthService(db_path=tmp_path / "auth.db")
    app.dependency_overrides[get_auth_service] = lambda: auth_svc

    resp = client.post(
        "/auth/register",
        json={
            "email": "  Alice@Example.COM ",
            "full_name": "Alice Doe",
            "password": "ValidPassword1",
        },
    )
    assert resp.status_code == 201
    body = resp.json()
    assert body["email"] == "alice@example.com"
    assert body["role"] == "analyst"
    assert body["is_active"] is True
    assert "hashed_password" not in body
    assert "password" not in body

    dup = client.post(
        "/auth/register",
        json={
            "email": "alice@example.com",
            "full_name": "Alice Clone",
            "password": "ValidPassword1",
        },
    )
    assert dup.status_code == 409


def test_login_json_and_oauth2_form_and_error_cases(client, tmp_path):
    auth_svc = AuthService(db_path=tmp_path / "auth.db")
    app.dependency_overrides[get_auth_service] = lambda: auth_svc

    user, token_data = _register_and_login(client, "bob@example.com", "StrongPass1", "Bob")
    assert token_data["token_type"] == "bearer"
    assert token_data["access_token"]
    assert token_data["refresh_token"]
    assert "hashed_password" not in token_data["user"]

    # OAuth2 password form login (used by Swagger UI Authorize padlock)
    form_resp = client.post(
        "/auth/login",
        data={"username": "bob@example.com", "password": "StrongPass1"},
    )
    assert form_resp.status_code == 200
    assert form_resp.json()["access_token"]

    # Wrong password -> 401
    bad_pw = client.post(
        "/auth/login",
        json={"email": "bob@example.com", "password": "WrongPassword1"},
    )
    assert bad_pw.status_code == 401

    # Non-existent user -> 401
    missing = client.post(
        "/auth/login",
        json={"email": "nobody@example.com", "password": "StrongPass1"},
    )
    assert missing.status_code == 401

    # Inactive user -> 403
    assert auth_svc.set_user_active(user["id"], False) is True
    inactive = client.post(
        "/auth/login",
        json={"email": "bob@example.com", "password": "StrongPass1"},
    )
    assert inactive.status_code == 403


def test_rate_limiting_returns_429_with_retry_after(client, tmp_path):
    auth_svc = AuthService(db_path=tmp_path / "auth.db")
    limiter = SlidingWindowRateLimiter(max_requests=3, window_seconds=60)
    app.dependency_overrides[get_auth_service] = lambda: auth_svc
    app.dependency_overrides[get_auth_rate_limiter] = lambda: limiter

    for _ in range(3):
        r = client.post("/auth/login", json={"email": "x@example.com", "password": "StrongPass1"})
        assert r.status_code == 401

    blocked = client.post("/auth/login", json={"email": "x@example.com", "password": "StrongPass1"})
    assert blocked.status_code == 429
    assert int(blocked.headers["Retry-After"]) >= 1


def test_access_token_validation_and_protected_endpoints(client, tmp_path):
    auth_svc = AuthService(db_path=tmp_path / "auth.db")
    app.dependency_overrides[get_auth_service] = lambda: auth_svc

    user, tokens = _register_and_login(client, "carol@example.com", "StrongPass1", "Carol")

    # /health stays public
    assert client.get("/health").status_code == 200

    # Protected endpoints reject unauthenticated requests
    assert client.get("/auth/me").status_code == 401
    assert client.post("/query/", json={"question": "test"}).status_code == 401
    assert client.post("/query/confirm", json={"confirmation_token": "abc"}).status_code == 401
    assert client.get("/history/").status_code == 401
    assert client.get("/schema/").status_code == 401
    assert client.post("/database/connect", json={}).status_code == 401

    # Valid Bearer token works on /auth/me
    me = client.get("/auth/me", headers={"Authorization": f"Bearer {tokens['access_token']}"})
    assert me.status_code == 200
    assert me.json()["email"] == "carol@example.com"

    # Expired token -> 401
    expired_payload = {
        "sub": str(user["id"]),
        "email": user["email"],
        "role": user["role"],
        "type": "access",
        "iat": datetime.now(timezone.utc) - timedelta(minutes=30),
        "exp": datetime.now(timezone.utc) - timedelta(minutes=5),
    }
    expired_tok = jwt.encode(expired_payload, auth_svc.secret_key, algorithm=JWT_ALGORITHM)
    assert (
        client.get("/auth/me", headers={"Authorization": f"Bearer {expired_tok}"}).status_code
        == 401
    )

    # Tampered signature -> 401
    tampered_tok = tokens["access_token"][:-4] + "XXXX"
    assert (
        client.get("/auth/me", headers={"Authorization": f"Bearer {tampered_tok}"}).status_code
        == 401
    )

    # Refresh token (or wrong type JWT) rejected as access token -> 401
    wrong_type_tok = jwt.encode(
        {
            "sub": str(user["id"]),
            "type": "refresh",
            "exp": datetime.now(timezone.utc) + timedelta(minutes=15),
        },
        auth_svc.secret_key,
        algorithm=JWT_ALGORITHM,
    )
    assert (
        client.get("/auth/me", headers={"Authorization": f"Bearer {wrong_type_tok}"}).status_code
        == 401
    )
    assert (
        client.get("/auth/me", headers={"Authorization": f"Bearer {tokens['refresh_token']}"}).status_code
        == 401
    )


def test_refresh_token_rotation_hash_storage_and_reuse_detection(client, tmp_path):
    db_file = tmp_path / "auth.db"
    auth_svc = AuthService(db_path=db_file)
    app.dependency_overrides[get_auth_service] = lambda: auth_svc

    _, initial = _register_and_login(client, "dave@example.com", "StrongPass1", "Dave")
    raw_refresh_1 = initial["refresh_token"]

    # Confirm raw refresh token is NEVER stored in SQLite; only SHA-256 hash is stored
    expected_hash = hashlib.sha256(raw_refresh_1.encode("utf-8")).hexdigest()
    with sqlite3.connect(db_file) as conn:
        rows = conn.execute("SELECT token_hash, revoked FROM refresh_tokens;").fetchall()
    assert len(rows) == 1
    assert rows[0][0] == expected_hash
    assert rows[0][0] != raw_refresh_1
    assert rows[0][1] == 0

    # Valid rotation returns new access + refresh pair
    rotated = client.post("/auth/refresh", json={"refresh_token": raw_refresh_1})
    assert rotated.status_code == 200
    raw_refresh_2 = rotated.json()["refresh_token"]
    assert raw_refresh_2 != raw_refresh_1

    # Reusing already-rotated raw_refresh_1 triggers reuse detection and revokes whole family
    reused = client.post("/auth/refresh", json={"refresh_token": raw_refresh_1})
    assert reused.status_code == 401
    assert "reuse" in reused.json()["detail"].lower()

    # The newer raw_refresh_2 in the same family must now also be revoked!
    after_family_revoke = client.post("/auth/refresh", json={"refresh_token": raw_refresh_2})
    assert after_family_revoke.status_code == 401


def test_logout_and_change_password_revoke_sessions(client, tmp_path):
    auth_svc = AuthService(db_path=tmp_path / "auth.db")
    app.dependency_overrides[get_auth_service] = lambda: auth_svc

    _, session1 = _register_and_login(client, "eve@example.com", "StrongPass1", "Eve")
    logout_resp = client.post("/auth/logout", json={"refresh_token": session1["refresh_token"]})
    assert logout_resp.status_code == 200
    assert (
        client.post("/auth/refresh", json={"refresh_token": session1["refresh_token"]}).status_code
        == 401
    )

    # Create two active sessions, then change password -> revokes ALL refresh sessions
    s2 = client.post("/auth/login", json={"email": "eve@example.com", "password": "StrongPass1"}).json()
    s3 = client.post("/auth/login", json={"email": "eve@example.com", "password": "StrongPass1"}).json()

    wrong_cur = client.post(
        "/auth/change-password",
        headers={"Authorization": f"Bearer {s2['access_token']}"},
        json={"current_password": "WrongPassword1", "new_password": "NewStrongPass2"},
    )
    assert wrong_cur.status_code == 401

    ok_change = client.post(
        "/auth/change-password",
        headers={"Authorization": f"Bearer {s2['access_token']}"},
        json={"current_password": "StrongPass1", "new_password": "NewStrongPass2"},
    )
    assert ok_change.status_code == 200

    assert client.post("/auth/refresh", json={"refresh_token": s2["refresh_token"]}).status_code == 401
    assert client.post("/auth/refresh", json={"refresh_token": s3["refresh_token"]}).status_code == 401

    # Old password fails, new password succeeds
    assert (
        client.post("/auth/login", json={"email": "eve@example.com", "password": "StrongPass1"}).status_code
        == 401
    )
    assert (
        client.post("/auth/login", json={"email": "eve@example.com", "password": "NewStrongPass2"}).status_code
        == 200
    )


def test_cross_user_isolation_history_and_confirmation_tokens(client, monkeypatch, tmp_path):
    db_file = tmp_path / "shared_isolation.db"
    auth_svc = AuthService(db_path=db_file)
    history_svc = HistoryService(db_path=db_file)

    fake_cursor = _FakeCursor(description=[("id",)], rows=[(1,)], rowcount=1)
    fake_conn = _FakeConnection(fake_cursor)
    fake_db = _FakeDatabase(fake_conn)
    fake_schema = MagicMock()
    fake_schema.get_schema.return_value = {"tables": {"books": {"columns": []}}}

    monkeypatch.setattr(query_service_module, "get_database", lambda: fake_db)
    monkeypatch.setattr(query_service_module, "SchemaService", lambda db: fake_schema)

    mock_llm = MagicMock()
    mock_llm.generate_sql.side_effect = [
        "SELECT id FROM books",
        "DELETE FROM books WHERE id = 1 RETURNING id",
    ]
    mock_llm.generate_answer.return_value = "Ok."

    query_svc = QueryService(
        llm_service=mock_llm,
        sql_safety_service=SQLSafetyService(),
        sql_execution_service=SQLExecutionService(),
        history_service=history_svc,
    )

    app.dependency_overrides[get_auth_service] = lambda: auth_svc
    app.dependency_overrides[get_history_service] = lambda: history_svc
    app.dependency_overrides[get_query_service] = lambda: query_svc

    _, user_a_tokens = _register_and_login(client, "usera@example.com", "StrongPass1", "User A")
    _, user_b_tokens = _register_and_login(client, "userb@example.com", "StrongPass1", "User B")
    headers_a = {"Authorization": f"Bearer {user_a_tokens['access_token']}"}
    headers_b = {"Authorization": f"Bearer {user_b_tokens['access_token']}"}

    # Register active connections for both users so route-level connection checks pass.
    fake_db_a = _FakeDatabase(_FakeConnection(_FakeCursor([], [])))
    fake_db_b = _FakeDatabase(_FakeConnection(_FakeCursor([], [])))
    database_manager._connections[user_a_tokens["user"]["id"]] = fake_db_a
    database_manager._urls[user_a_tokens["user"]["id"]] = "postgresql://fake:fake@localhost:5432/fake"
    database_manager._connections[user_b_tokens["user"]["id"]] = fake_db_b
    database_manager._urls[user_b_tokens["user"]["id"]] = "postgresql://fake:fake@localhost:5432/fake"

    # User A executes a SELECT and stages a DELETE
    r_select = client.post("/query/", headers=headers_a, json={"question": "List books"})
    assert r_select.status_code == 200
    r_delete = client.post("/query/", headers=headers_a, json={"question": "Delete book 1"})
    assert r_delete.status_code == 200
    token_a = r_delete.json()["confirmation_token"]
    assert token_a

    # User A sees 2 entries; User B sees 0 entries
    hist_a = client.get("/history/", headers=headers_a).json()
    hist_b = client.get("/history/", headers=headers_b).json()
    assert hist_a["total"] == 2
    assert hist_b["total"] == 0
    entry_a_id = hist_a["items"][0]["id"]

    # User B cannot read, delete, or rerun User A's history entry (404)
    assert client.get(f"/history/{entry_a_id}", headers=headers_b).status_code == 404
    assert client.delete(f"/history/{entry_a_id}", headers=headers_b).status_code == 404
    assert client.post(f"/history/{entry_a_id}/rerun", headers=headers_b).status_code == 404

    # User B cannot confirm User A's confirmation_token (404), and token remains usable by User A
    assert (
        client.post(
            "/query/confirm",
            headers=headers_b,
            json={"confirmation_token": token_a},
        ).status_code
        == 404
    )
    confirm_a = client.post(
        "/query/confirm",
        headers=headers_a,
        json={"confirmation_token": token_a},
    )
    assert confirm_a.status_code == 200
    assert confirm_a.json()["result"]["rows_affected"] == 1


def test_history_service_migrates_legacy_table_without_user_id(tmp_path):
    legacy_db = tmp_path / "legacy_history.db"
    with sqlite3.connect(legacy_db) as conn:
        conn.execute(
            """
            CREATE TABLE query_history (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                question TEXT NOT NULL,
                sql TEXT,
                safe INTEGER NOT NULL,
                status TEXT NOT NULL,
                risk_score INTEGER,
                risk_level TEXT,
                row_count INTEGER,
                rows_affected INTEGER,
                execution_time_ms REAL,
                answer TEXT,
                message TEXT,
                result_preview_json TEXT,
                created_at TEXT NOT NULL
            );
            """
        )
        conn.execute(
            """
            INSERT INTO query_history (question, sql, safe, status, created_at)
            VALUES ('Legacy question', 'SELECT 1', 1, 'executed', '2026-01-01T00:00:00+00:00');
            """
        )

    service = HistoryService(db_path=legacy_db)
    with sqlite3.connect(legacy_db) as conn:
        cols = {row[1] for row in conn.execute("PRAGMA table_info(query_history);").fetchall()}
    assert "user_id" in cols

    legacy_entry = service.get_entry(1)
    assert legacy_entry is not None
    assert legacy_entry["question"] == "Legacy question"
    assert legacy_entry["user_id"] is None
