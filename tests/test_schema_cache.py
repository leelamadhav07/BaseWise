from unittest.mock import MagicMock

from fastapi.testclient import TestClient
import pytest

from app.dependencies import database as db_dep
from app.dependencies.auth import get_current_active_user
from app.dependencies.database import database_manager
from app.main import app
from app.routers import schema as schema_router
from app.schemas.auth import UserResponse
from app.services import schema_service as schema_module
from app.services.schema_service import SchemaService


class _CountingCursor:
    def __init__(self, responses):
        self._responses = list(responses)
        self.execute_calls = 0

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return False

    def execute(self, query, params=None):
        self._current = self._responses[self.execute_calls % len(self._responses)]
        self.execute_calls += 1

    def fetchall(self):
        return self._current


class _CountingConnection:
    def __init__(self, cursor):
        self._cursor = cursor
        self.commits = 0

    def cursor(self):
        return self._cursor

    def commit(self):
        self.commits += 1

    def rollback(self):
        pass


class _FakeDatabase:
    def __init__(self, connection, url="postgresql://test/db"):
        self.connection = connection
        self.database_url = url

    def is_connected(self):
        return True


@pytest.fixture
def client():
    app.dependency_overrides[get_current_active_user] = lambda: UserResponse(
        id=1,
        email="analyst@example.com",
        full_name="Test Analyst",
        role="analyst",
        is_active=True,
        created_at="2026-01-01T00:00:00+00:00",
        updated_at="2026-01-01T00:00:00+00:00",
    )
    # Register an active connection for user 1 so route-level connection checks pass.
    database_manager._connections[1] = _FakeDatabase(_CountingConnection(_CountingCursor([])))
    database_manager._urls[1] = "postgresql://fake:fake@localhost:5432/fake"
    try:
        yield TestClient(app)
    finally:
        app.dependency_overrides.clear()
        database_manager._connections.clear()
        database_manager._urls.clear()


def test_schema_cache_hit_and_ttl_expiration(monkeypatch):
    cursor = _CountingCursor(
        responses=[
            [("books",)],
            [("books", "id", "integer", "NO")],
            [],
        ]
    )
    db = _FakeDatabase(_CountingConnection(cursor))
    now = [100.0]
    monkeypatch.setattr(schema_module.time, "monotonic", lambda: now[0])

    svc = SchemaService(db, cache_ttl_seconds=60)
    first = svc.get_schema()
    assert cursor.execute_calls == 3

    # Mutating returned dict must not corrupt cache
    first["tables"]["books"]["columns"].append({"name": "fake", "type": "text", "nullable": True})

    now[0] = 150.0  # Still within 60s TTL
    second = svc.get_schema()
    assert cursor.execute_calls == 3
    assert len(second["tables"]["books"]["columns"]) == 1

    now[0] = 161.0  # Past 60s TTL
    third = svc.get_schema()
    assert cursor.execute_calls == 6
    assert "books" in third["tables"]


def test_post_schema_refresh_invalidates_cache_and_requires_auth(client, monkeypatch):
    cursor = _CountingCursor(
        responses=[
            [("books",)],
            [("books", "id", "integer", "NO")],
            [],
            [("books",), ("orders",)],
            [("books", "id", "integer", "NO"), ("orders", "id", "integer", "NO")],
            [],
        ]
    )
    fake_db = _FakeDatabase(_CountingConnection(cursor))
    monkeypatch.setattr(schema_router, "get_database", lambda: fake_db)

    first = client.get("/schema/")
    assert first.status_code == 200
    assert list(first.json()["tables"].keys()) == ["books"]
    assert cursor.execute_calls == 3

    # Cached hit
    second = client.get("/schema/")
    assert second.status_code == 200
    assert cursor.execute_calls == 3

    # POST /schema/refresh clears cache and fetches updated schema
    refreshed = client.post("/schema/refresh")
    assert refreshed.status_code == 200
    assert list(refreshed.json()["tables"].keys()) == ["books", "orders"]
    assert cursor.execute_calls == 6

    # Auth enforced when override removed
    app.dependency_overrides.pop(get_current_active_user, None)
    assert client.post("/schema/refresh").status_code == 401


def test_connect_user_database_invalidates_schema_cache(monkeypatch):
    cursor = _CountingCursor(
        responses=[
            [("books",)],
            [("books", "id", "integer", "NO")],
            [],
        ]
    )
    fake_old_db = _FakeDatabase(_CountingConnection(cursor))
    SchemaService(fake_old_db, cache_ttl_seconds=300, user_id=7).get_schema()
    assert cursor.execute_calls == 3

    fake_new_db = MagicMock()
    fake_new_db.is_connected.return_value = True
    monkeypatch.setattr(db_dep, "Database", lambda url: fake_new_db)

    db_dep.connect_user_database("postgresql://user:pass@localhost:5432/newdb", user_id=7)
    # Cache should be empty after reconnect so calling get_schema re-queries DB
    SchemaService(fake_old_db, cache_ttl_seconds=300, user_id=7).get_schema()
    assert cursor.execute_calls == 6
