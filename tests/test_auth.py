"""
tests/test_auth.py
------------------
Authentication & authorisation tests for PRMAMS Phase 11.

Covers:
  1. Unauthenticated access to protected endpoints returns 401.
  2. Wrong password returns 401.
  3. Valid admin login returns a token and user object without password_hash.
  4. Registration forces role='user' (never admin).
  5. Standard 'user' role receives 403 on Admin-only endpoints.
  6. Admin role succeeds on all Admin-only endpoints.
  7. GET /api/auth/me returns the authenticated user's profile.
"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient


# ---------------------------------------------------------------------------
# Shared fixtures
# ---------------------------------------------------------------------------

@pytest.fixture(scope="module")
def _db(tmp_path_factory):
    """Isolated SQLite database for auth tests."""
    return tmp_path_factory.mktemp("auth_db") / "test_auth.db"


@pytest.fixture(scope="module")
def raw_client(_db):
    """Unauthenticated TestClient — no default auth headers."""
    import app.db.database as _db_mod
    _db_mod.DB_PATH = _db

    from app.db.schema import create_all_tables
    from app.db.seed_data import seed_database

    create_all_tables()
    seed_database(force=True)

    from app.main import app as fastapi_app

    with TestClient(fastapi_app, raise_server_exceptions=True) as c:
        yield c


@pytest.fixture(scope="module")
def admin_client(raw_client):
    """TestClient authenticated as the demo admin."""
    resp = raw_client.post(
        "/api/auth/login", json={"username": "admin", "password": "Admin@123"}
    )
    assert resp.status_code == 200
    token = resp.json()["access_token"]
    raw_client.headers.update({"Authorization": f"Bearer {token}"})
    yield raw_client
    # Tear down: remove the header so other tests that use raw_client aren't affected
    raw_client.headers.pop("Authorization", None)


@pytest.fixture(scope="module")
def user_client(_db):
    """Separate TestClient authenticated as the demo analyst (role='user')."""
    import app.db.database as _db_mod
    _db_mod.DB_PATH = _db

    from app.main import app as fastapi_app

    with TestClient(fastapi_app, raise_server_exceptions=True) as c:
        resp = c.post(
            "/api/auth/login", json={"username": "analyst", "password": "User@123"}
        )
        assert resp.status_code == 200
        token = resp.json()["access_token"]
        c.headers.update({"Authorization": f"Bearer {token}"})
        yield c


# ===========================================================================
# 1. Unauthenticated access
# ===========================================================================

class TestUnauthenticated:
    """Protected endpoints must return 401 without a Bearer token."""

    PROTECTED = [
        ("GET",  "/api/projects/"),
        ("GET",  "/api/risks/"),
        ("GET",  "/api/mitigations/"),
        ("GET",  "/api/analytics/dashboard"),
        ("GET",  "/api/metadata"),
    ]

    @pytest.mark.parametrize("method,path", PROTECTED)
    def test_no_token_returns_401(self, raw_client, method, path):
        # Ensure no auth header is present for this test
        raw_client.headers.pop("Authorization", None)
        resp = raw_client.request(method, path)
        assert resp.status_code == 401, (
            f"{method} {path} should require auth but returned {resp.status_code}"
        )

    def test_public_health_no_auth(self, raw_client):
        """GET /api/health must be reachable without a token."""
        raw_client.headers.pop("Authorization", None)
        resp = raw_client.get("/api/health")
        assert resp.status_code == 200

    def test_public_root_no_auth(self, raw_client):
        """GET / (SPA) must be reachable without a token."""
        raw_client.headers.pop("Authorization", None)
        resp = raw_client.get("/")
        assert resp.status_code == 200


# ===========================================================================
# 2. Wrong credentials
# ===========================================================================

class TestWrongCredentials:
    def test_wrong_password_returns_401(self, raw_client):
        raw_client.headers.pop("Authorization", None)
        resp = raw_client.post(
            "/api/auth/login", json={"username": "admin", "password": "wrong-password"}
        )
        assert resp.status_code == 401

    def test_nonexistent_user_returns_401(self, raw_client):
        raw_client.headers.pop("Authorization", None)
        resp = raw_client.post(
            "/api/auth/login", json={"username": "ghost", "password": "whatever"}
        )
        assert resp.status_code == 401


# ===========================================================================
# 3. Successful admin login
# ===========================================================================

class TestAdminLogin:
    def test_login_returns_token(self, raw_client):
        raw_client.headers.pop("Authorization", None)
        resp = raw_client.post(
            "/api/auth/login", json={"username": "admin", "password": "Admin@123"}
        )
        assert resp.status_code == 200
        data = resp.json()
        assert "access_token" in data
        assert data["token_type"] == "bearer"

    def test_login_user_has_no_password_hash(self, raw_client):
        raw_client.headers.pop("Authorization", None)
        resp = raw_client.post(
            "/api/auth/login", json={"username": "admin", "password": "Admin@123"}
        )
        assert resp.status_code == 200
        user = resp.json()["user"]
        assert "password_hash" not in user
        assert user["role"] == "admin"
        assert "username" in user
        assert "full_name" in user


# ===========================================================================
# 4. Registration forces role='user'
# ===========================================================================

class TestRegistration:
    def test_register_creates_user_role(self, raw_client):
        raw_client.headers.pop("Authorization", None)
        resp = raw_client.post(
            "/api/auth/register",
            json={
                "username": "newbie_test",
                "password": "Secret99",
                "full_name": "New User",
                "email": "newbie@test.local",
            },
        )
        assert resp.status_code == 201
        data = resp.json()
        assert data["role"] == "user", "Registration must always create role='user'"
        assert "password_hash" not in data

    def test_register_duplicate_username_returns_409(self, raw_client):
        raw_client.headers.pop("Authorization", None)
        # Register once
        raw_client.post(
            "/api/auth/register",
            json={
                "username": "dup_user_x",
                "password": "Secret99",
                "full_name": "Dup User",
                "email": "dup@test.local",
            },
        )
        # Register again with same username
        resp = raw_client.post(
            "/api/auth/register",
            json={
                "username": "dup_user_x",
                "password": "Secret99",
                "full_name": "Dup User",
                "email": "dup2@test.local",
            },
        )
        assert resp.status_code == 409


# ===========================================================================
# 5. Standard user gets 403 on Admin-only endpoints
# ===========================================================================

class TestUserRoleRestrictions:
    def test_user_cannot_delete_project(self, user_client):
        resp = user_client.delete("/api/projects/PRJ-001")
        assert resp.status_code == 403

    def test_user_cannot_access_users_list(self, user_client):
        resp = user_client.get("/api/auth/users")
        assert resp.status_code == 403

    def test_user_cannot_reset_synthetic(self, user_client):
        resp = user_client.post("/api/data/reset-synthetic")
        assert resp.status_code == 403

    def test_user_can_read_projects(self, user_client):
        """Standard user must still be able to READ data."""
        resp = user_client.get("/api/projects/")
        assert resp.status_code == 200


# ===========================================================================
# 6. Admin succeeds on Admin-only endpoints
# ===========================================================================

class TestAdminPermissions:
    def test_admin_can_access_users_list(self, admin_client):
        resp = admin_client.get("/api/auth/users")
        assert resp.status_code == 200
        users = resp.json()
        assert isinstance(users, list)
        assert any(u["username"] == "admin" for u in users)
        # No password hashes leaked
        for u in users:
            assert "password_hash" not in u

    def test_admin_can_delete_project(self, admin_client):
        """Admin must be able to delete a project."""
        resp = admin_client.delete("/api/projects/PRJ-040")
        assert resp.status_code == 200


# ===========================================================================
# 7. GET /api/auth/me
# ===========================================================================

class TestMe:
    def test_me_returns_current_user(self, raw_client):
        raw_client.headers.pop("Authorization", None)
        # Login first
        login = raw_client.post(
            "/api/auth/login", json={"username": "analyst", "password": "User@123"}
        )
        token = login.json()["access_token"]
        raw_client.headers.update({"Authorization": f"Bearer {token}"})

        resp = raw_client.get("/api/auth/me")
        assert resp.status_code == 200
        user = resp.json()
        assert user["username"] == "analyst"
        assert user["role"] == "user"
        assert "password_hash" not in user

    def test_me_requires_auth(self, raw_client):
        raw_client.headers.pop("Authorization", None)
        resp = raw_client.get("/api/auth/me")
        assert resp.status_code == 401
