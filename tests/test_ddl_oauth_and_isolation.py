from unittest.mock import MagicMock

from fastapi.testclient import TestClient
import pytest

from app.main import app
from app.routers.integrations import reset_supabase_oauth_state
from app.routers.oauth import reset_oauth_states
from app.services import query_service as query_service_module
from app.services.auth_service import AuthService
from app.services.llm_service import DDL_ERROR_MESSAGE
from app.services.query_service import QueryService
from app.services.schema_selector import SchemaSelector
from app.services.sql_safety_service import SQLSafetyService


@pytest.fixture(autouse=True)
def _clean_oauth_state():
    reset_oauth_states()
    reset_supabase_oauth_state()
    yield
    reset_oauth_states()
    reset_supabase_oauth_state()


# ---------------------------------------------------------------------------
# Internal app-state table collision guard
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "sql",
    [
        "SELECT * FROM refresh_tokens;",
        "DELETE FROM query_history WHERE id = 1;",
        "UPDATE public.oauth_accounts SET provider = 'x' WHERE id = 1;",
        "ALTER TABLE query_history ADD COLUMN leaked TEXT;",
    ],
)
def test_internal_app_tables_are_blocked_in_public_schema(sql):
    assessment = SQLSafetyService().assess_risk(sql)
    assert assessment["safe"] is False
    assert assessment["risk_level"] == "blocked"
    assert "internal" in assessment["message"].lower()


def test_users_table_guard_triggers_only_when_auth_columns_present():
    safety = SQLSafetyService()
    customer_schema = {
        "tables": {
            "users": {
                "columns": [{"name": "id", "type": "integer"}, {"name": "display_name", "type": "text"}],
                "primary_keys": ["id"],
                "foreign_keys": [],
            }
        }
    }
    internal_auth_schema = {
        "tables": {
            "users": {
                "columns": [{"name": "id", "type": "bigint"}, {"name": "hashed_password", "type": "text"}],
                "primary_keys": ["id"],
                "foreign_keys": [],
            }
        }
    }

    assert safety.assess_risk("SELECT id FROM users;", schema=customer_schema)["safe"] is True
    blocked_read = safety.assess_risk("SELECT id FROM users;", schema=internal_auth_schema)
    assert blocked_read["safe"] is False
    assert "internal" in blocked_read["message"].lower()
    blocked_write = safety.assess_risk(
        "UPDATE users SET hashed_password = 'x' WHERE id = 1;",
        schema=internal_auth_schema,
    )
    assert blocked_write["safe"] is False
    assert "internal" in blocked_write["message"].lower()


# ---------------------------------------------------------------------------
# DDL HITL confirmation & DROP/TRUNCATE blocking
# ---------------------------------------------------------------------------


def test_query_service_routes_create_and_alter_table_through_hitl(monkeypatch):
    fake_db = object()
    fake_schema_service = MagicMock()
    fake_schema_service.get_schema.return_value = {
        "tables": {
            "orders": {
                "columns": [{"name": "id", "type": "integer"}],
                "primary_keys": ["id"],
                "foreign_keys": [],
            }
        }
    }
    monkeypatch.setattr(query_service_module, "get_database", lambda: fake_db)
    monkeypatch.setattr(query_service_module, "SchemaService", lambda db: fake_schema_service)

    mock_llm = MagicMock()
    mock_llm.generate_sql.return_value = "CREATE TABLE invoices (id INT PRIMARY KEY, amount NUMERIC);"
    mock_exec = MagicMock()
    mock_exec.execute.side_effect = [
        {"columns": [], "rows": [], "row_count": 0, "rows_affected": 0, "committed": False},
        {"columns": [], "rows": [], "row_count": 0, "rows_affected": 0},
    ]

    service = QueryService(
        llm_service=mock_llm,
        sql_safety_service=SQLSafetyService(),
        sql_execution_service=mock_exec,
    )

    staged = service.process_question("Create table invoices with id and amount", user_id=1)
    assert staged["safe"] is True
    assert staged["requires_confirmation"] is True
    assert staged["risk_level"] == "high"
    assert 80 <= staged["risk_score"] <= 95
    assert "DDL" in staged["message"]
    assert mock_exec.execute.call_args_list[0].kwargs["dry_run"] is True

    confirmed = service.confirm_query(staged["confirmation_token"], user_id=1)
    assert confirmed["safe"] is True
    assert "CREATE" in confirmed["message"]


def test_query_service_stages_drop_user_table_through_hitl(monkeypatch):
    """DROP TABLE against a user table is allowed, staged for HITL, and never auto-executed."""
    fake_db = object()
    fake_schema_service = MagicMock()
    fake_schema_service.get_schema.return_value = {
        "tables": {
            "orders": {"columns": [{"name": "id", "type": "integer"}]}
        }
    }
    monkeypatch.setattr(query_service_module, "get_database", lambda: fake_db)
    monkeypatch.setattr(query_service_module, "SchemaService", lambda db: fake_schema_service)

    mock_llm = MagicMock()
    mock_llm.generate_sql.return_value = "DROP TABLE orders;"
    mock_exec = MagicMock()
    mock_exec.execute.return_value = {
        "columns": [], "rows": [], "row_count": 0, "rows_affected": 0,
        "committed": False, "limit_exceeded": False,
    }

    service = QueryService(
        llm_service=mock_llm,
        sql_safety_service=SQLSafetyService(),
        sql_execution_service=mock_exec,
    )
    staged = service.process_question("drop table orders", user_id=1)
    assert staged["safe"] is True
    assert staged["risk_level"] == "high"
    assert staged["requires_confirmation"] is True
    assert staged["status"] == "pending_confirmation"
    assert "DROP TABLE orders" in staged["sql"]
    assert staged["result"] is None
    mock_exec.execute.assert_called_once_with(
        fake_db, "DROP TABLE orders;", is_mutation=True, dry_run=True
    )


# ---------------------------------------------------------------------------
# Complex multi-entity schema selector expansion (top 5 + 2-hop FK)
# ---------------------------------------------------------------------------


def test_schema_selector_expands_to_five_matches_and_two_hop_fks_for_complex_sql():
    schema = {
        "tables": {
            "customers": {
                "columns": [{"name": "id", "type": "int"}, {"name": "customer_name", "type": "text"}],
                "primary_keys": ["id"],
                "foreign_keys": [],
            },
            "orders": {
                "columns": [{"name": "id", "type": "int"}, {"name": "customer_id", "type": "int"}],
                "primary_keys": ["id"],
                "foreign_keys": [{"column": "customer_id", "references_table": "customers", "references_column": "id"}],
            },
            "payments": {
                "columns": [{"name": "id", "type": "int"}, {"name": "order_id", "type": "int"}],
                "primary_keys": ["id"],
                "foreign_keys": [{"column": "order_id", "references_table": "orders", "references_column": "id"}],
            },
            "shipments": {
                "columns": [{"name": "id", "type": "int"}, {"name": "order_id", "type": "int"}],
                "primary_keys": ["id"],
                "foreign_keys": [{"column": "order_id", "references_table": "orders", "references_column": "id"}],
            },
            "refunds": {
                "columns": [{"name": "id", "type": "int"}, {"name": "payment_id", "type": "int"}],
                "primary_keys": ["id"],
                "foreign_keys": [{"column": "payment_id", "references_table": "payments", "references_column": "id"}],
            },
            "audit_logs": {
                "columns": [{"name": "id", "type": "int"}, {"name": "event", "type": "text"}],
                "primary_keys": ["id"],
                "foreign_keys": [],
            },
        }
    }

    result = SchemaSelector().select(
        schema,
        "Compare orders payments shipments refunds with customer join",
    )
    selected = set(result["selected_tables"])
    assert {"customers", "orders", "payments", "shipments", "refunds"}.issubset(selected)
    assert "audit_logs" not in selected


# ---------------------------------------------------------------------------
# OAuth 2.0 & Supabase integration scaffolding
# ---------------------------------------------------------------------------


def test_oauth_providers_and_unconfigured_responses(monkeypatch):
    for var in (
        "GOOGLE_CLIENT_ID",
        "GOOGLE_CLIENT_SECRET",
        "GITHUB_CLIENT_ID",
        "GITHUB_CLIENT_SECRET",
        "SUPABASE_OAUTH_CLIENT_ID",
        "SUPABASE_OAUTH_CLIENT_SECRET",
    ):
        monkeypatch.delenv(var, raising=False)

    client = TestClient(app)

    providers = client.get("/auth/oauth/providers")
    assert providers.status_code == 200
    assert providers.json() == {"google": False, "github": False, "supabase": False}

    assert client.get("/auth/oauth/google/login").status_code == 503
    assert client.get("/auth/oauth/github/login").status_code == 503
    assert client.get("/auth/oauth/unknown/login").status_code == 400


def test_oauth_callback_rejects_invalid_or_missing_state(monkeypatch):
    monkeypatch.setenv("GOOGLE_CLIENT_ID", "test-client-id")
    monkeypatch.setenv("GOOGLE_CLIENT_SECRET", "test-client-secret")
    monkeypatch.setenv("SUPABASE_OAUTH_CLIENT_ID", "supa-id")
    monkeypatch.setenv("SUPABASE_OAUTH_CLIENT_SECRET", "supa-secret")

    client = TestClient(app)

    login_res = client.get("/auth/oauth/google/login")
    assert login_res.status_code == 200
    assert "accounts.google.com" in login_res.json()["authorization_url"]

    bad_state = client.get("/auth/oauth/google/callback?code=abc&state=forged")
    assert bad_state.status_code == 400
    assert "state" in bad_state.json()["detail"].lower()

    bad_supa = client.get("/integrations/supabase/callback?code=abc&state=forged&format=json")
    assert bad_supa.status_code == 400
    assert "expired" in bad_supa.json()["detail"].lower()

    bad_supa_browser = client.get(
        "/integrations/supabase/callback?code=abc&state=forged",
        follow_redirects=False,
        headers={"Accept": "text/html"},
    )
    assert bad_supa_browser.status_code == 302
    assert "supabase=error" in bad_supa_browser.headers["location"]

    # Unauthenticated Supabase connect/projects must return 401
    assert client.get("/integrations/supabase/connect").status_code == 401
    assert client.get("/integrations/supabase/projects").status_code == 401


def test_auth_service_upsert_oauth_user_idempotent(tmp_path):
    auth = AuthService(db_path=tmp_path / "oauth_test.db")
    first = auth.upsert_oauth_user(
        email="OAuthUser@Example.com",
        full_name="OAuth Dev",
        provider="google",
    )
    second = auth.upsert_oauth_user(
        email="oauthuser@example.com",
        full_name="Ignored Name",
        provider="github",
    )
    assert first["id"] == second["id"]
    assert first["email"] == "oauthuser@example.com"
    tokens = auth.issue_token_pair(second)
    assert tokens["access_token"]
    assert tokens["refresh_token"]


def test_oauth_callbacks_redirect_with_fragment_and_support_json_mode(monkeypatch, tmp_path):
    from app.dependencies.auth import get_auth_service
    from app.routers import integrations as integrations_module
    from app.routers import oauth as oauth_module

    monkeypatch.setenv("FRONTEND_URL", "http://localhost:5173")
    monkeypatch.setenv("GOOGLE_CLIENT_ID", "test-google-id")
    monkeypatch.setenv("GOOGLE_CLIENT_SECRET", "test-google-secret")
    monkeypatch.setenv("GITHUB_CLIENT_ID", "test-github-id")
    monkeypatch.setenv("GITHUB_CLIENT_SECRET", "test-github-secret")
    monkeypatch.setenv("SUPABASE_OAUTH_CLIENT_ID", "test-supa-id")
    monkeypatch.setenv("SUPABASE_OAUTH_CLIENT_SECRET", "test-supa-secret")

    auth_svc = AuthService(db_path=tmp_path / "oauth_redirect.db")
    app.dependency_overrides[get_auth_service] = lambda: auth_svc
    monkeypatch.setattr(
        oauth_module,
        "_exchange_code_for_profile",
        lambda provider, _code, _cfg: (f"{provider}@example.com", f"{provider.title()} User"),
    )

    try:
        client = TestClient(app)

        # Browser redirect for Google (fragment tokens, no query tokens)
        g_state = client.get("/auth/oauth/google/login").json()["state"]
        g_redirect = client.get(
            f"/auth/oauth/google/callback?code=valid&state={g_state}",
            follow_redirects=False,
            headers={"Accept": "text/html"},
        )
        assert g_redirect.status_code == 302
        location = g_redirect.headers["location"]
        assert location.startswith("http://localhost:5173/oauth/callback#")
        assert "access_token=" in location
        assert "refresh_token=" in location

        # Explicit ?format=json for GitHub returns JSON directly
        gh_state = client.get("/auth/oauth/github/login").json()["state"]
        gh_json = client.get(
            f"/auth/oauth/github/callback?code=valid&state={gh_state}&format=json",
            follow_redirects=False,
        )
        assert gh_json.status_code == 200
        assert gh_json.json()["user"]["email"] == "github@example.com"
        assert gh_json.json()["access_token"]

        # Accept: application/json also returns JSON directly
        g_state_2 = client.get("/auth/oauth/google/login").json()["state"]
        g_json = client.get(
            f"/auth/oauth/google/callback?code=valid&state={g_state_2}",
            follow_redirects=False,
            headers={"Accept": "application/json"},
        )
        assert g_json.status_code == 200
        assert g_json.json()["user"]["email"] == "google@example.com"

        # Supabase OAuth callback redirects to /workspace?supabase=connected for browsers
        user_tokens = auth_svc.issue_token_pair(
            auth_svc.upsert_oauth_user(email="supa@example.com", full_name="Supa", provider="google")
        )
        supa_headers = {"Authorization": f"Bearer {user_tokens['access_token']}"}
        supa_connect = client.get("/integrations/supabase/connect", headers=supa_headers).json()
        supa_state = supa_connect["state"]
        assert "code_challenge=" in supa_connect["authorization_url"]
        assert "code_challenge_method=S256" in supa_connect["authorization_url"]

        captured_requests = []

        class _FakeResp:
            def __init__(self, body: bytes):
                self._body = body

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

            def read(self):
                return self._body

        def _fake_urlopen(req, timeout=10):
            captured_requests.append(req)
            if "/v1/oauth/token" in req.full_url:
                if req.data and b"grant_type=refresh_token" in req.data:
                    return _FakeResp(b'{"access_token": "refreshed-supa-token", "refresh_token": "new-refresh", "expires_in": 3600}')
                return _FakeResp(b'{"access_token": "fake-supa-token", "refresh_token": "fake-refresh", "expires_in": 3600}')
            if req.full_url.endswith("/database/query/read-only"):
                if b"information_schema.tables" in req.data:
                    return _FakeResp(b'[{"table_name": "orders"}]')
                return _FakeResp(b'[{"id": 1, "total": 42}]')
            if req.full_url.endswith("/database/query"):
                return _FakeResp(b'[]')
            return _FakeResp(
                b'[{"id":"projabc","name":"Demo App","region":"us-east-1","status":"ACTIVE_HEALTHY"}]'
            )

        monkeypatch.setattr(integrations_module, "urlopen", _fake_urlopen)
        from app.services import supabase_db_adapter as adapter_module
        monkeypatch.setattr(adapter_module, "urlopen", _fake_urlopen)

        supa_redirect = client.get(
            f"/integrations/supabase/callback?code=valid&state={supa_state}",
            follow_redirects=False,
            headers={"Accept": "text/html"},
        )
        assert supa_redirect.status_code == 302
        assert supa_redirect.headers["location"] == "http://localhost:5173/workspace?supabase=connected"

        # Verify Basic auth header, User-Agent, and PKCE code_verifier were sent
        token_req = captured_requests[0]
        assert token_req.get_header("Authorization").startswith("Basic ")
        assert token_req.get_header("User-agent") == "BaseWise-OAuth/1.0"
        assert b"code_verifier=" in token_req.data

        # Verify status, project list, passwordless connect, and DB status metadata
        assert client.get("/integrations/supabase/status", headers=supa_headers).json()["connected"] is True
        projects_res = client.get("/integrations/supabase/projects", headers=supa_headers)
        assert projects_res.status_code == 200
        assert projects_res.json()["projects"][0]["id"] == "projabc"

        connect_res = client.post(
            "/integrations/supabase/projects/projabc/connect?name=Demo+App",
            headers=supa_headers,
        )
        assert connect_res.status_code == 200
        assert connect_res.json() == {
            "success": True,
            "message": "Connected to Demo App.",
            "database": "Demo App",
            "provider": "supabase",
            "mode": "oauth",
        }

        status_res = client.get("/database/status", headers=supa_headers).json()
        assert status_res["connected"] is True
        assert status_res["database"] == "Demo App"
        assert status_res["provider"] == "supabase"
        assert status_res["mode"] == "oauth"
        assert status_res["host"] is None

        # Verify invalid project ref rejected
        assert (
            client.post("/integrations/supabase/projects/BAD_REF!/connect", headers=supa_headers).status_code
            == 400
        )

        # Verify dry-run wraps mutation in BEGIN; ...; ROLLBACK; on OAuth adapter
        from app.dependencies.database import database_manager
        from app.services.sql_execution_service import SQLExecutionService
        active_db = database_manager.get_database(user_tokens["user"]["id"])
        dry_res = SQLExecutionService().execute(
            active_db,
            "UPDATE orders SET total = 0 WHERE id = 1",
            is_mutation=True,
            dry_run=True,
        )
        assert dry_res["committed"] is False
        assert any(
            b"BEGIN; UPDATE orders SET total = 0 WHERE id = 1; ROLLBACK;" in (r.data or b"")
            for r in captured_requests
        )

        # Verify automatic token refresh when expired
        with integrations_module._lock:
            integrations_module._user_tokens[user_tokens["user"]["id"]]["expires_at"] = 0
        refreshed = integrations_module._get_valid_access_token(user_tokens["user"]["id"])
        assert refreshed == "refreshed-supa-token"

        # Supabase browser error redirects cleanly instead of raw JSON
        supa_err = client.get(
            "/integrations/supabase/callback?error=access_denied&error_description=User+cancelled",
            follow_redirects=False,
            headers={"Accept": "text/html"},
        )
        assert supa_err.status_code == 302
        assert supa_err.headers["location"].startswith("http://localhost:5173/workspace?supabase=error")

        # Disconnect clears both OAuth token and active DB handle
        assert client.post("/integrations/supabase/disconnect", headers=supa_headers).json()["connected"] is False
        assert client.get("/database/status", headers=supa_headers).json()["connected"] is False

        # Missing token returns clean 400 (no password error dead-end)
        assert (
            client.post("/integrations/supabase/projects/projabc/connect", headers=supa_headers).status_code
            == 400
        )

        # Supabase JSON mode
        supa_state_2 = client.get("/integrations/supabase/connect", headers=supa_headers).json()["state"]
        supa_json = client.get(
            f"/integrations/supabase/callback?code=valid&state={supa_state_2}&format=json",
            follow_redirects=False,
        )
        assert supa_json.status_code == 200
        assert supa_json.json() == {"connected": True, "provider": "supabase"}
    finally:
        app.dependency_overrides.pop(get_auth_service, None)
