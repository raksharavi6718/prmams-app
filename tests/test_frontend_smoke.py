"""
tests/test_frontend_smoke.py
----------------------------
Smoke tests verifying that the PRMAMS frontend is served correctly.

Checks:
  1. GET / returns HTTP 200 with HTML content.
  2. GET /static/css/styles.css returns 200.
  3. GET /static/js/ui.js returns 200.
  4. GET /static/js/dashboard.js returns 200.
  5. GET /static/js/app.js returns 200.
  6. GET / response contains the PRMAMS SPA shell markers.
"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient


# ---------------------------------------------------------------------------
# Session-scoped fixture — reuse tmp DB pattern from other test modules
# ---------------------------------------------------------------------------

@pytest.fixture(scope="module")
def fe_client(tmp_path_factory):
    """TestClient backed by a temporary database, seeded once for the module, authenticated as admin."""
    tmp_db = tmp_path_factory.mktemp("fe_smoke_db") / "fe_smoke.db"

    import app.db.database as _db_mod
    _db_mod.DB_PATH = tmp_db

    from app.db.schema import create_all_tables
    from app.db.seed_data import seed_database

    create_all_tables()
    seed_database(force=True)

    from app.main import app as fastapi_app

    with TestClient(fastapi_app, raise_server_exceptions=True) as c:
        # Obtain an admin token so metadata/data endpoints pass auth
        resp = c.post("/api/auth/login", json={"username": "admin", "password": "Admin@123"})
        assert resp.status_code == 200, f"Admin login failed in fe_client fixture: {resp.text}"
        token = resp.json()["access_token"]
        c.headers.update({"Authorization": f"Bearer {token}"})
        yield c


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------

class TestFrontendSmoke:
    """Verify GET / and static assets are served with HTTP 200."""

    def test_root_returns_200(self, fe_client):
        """GET / should return 200 OK."""
        resp = fe_client.get("/")
        assert resp.status_code == 200, f"Expected 200, got {resp.status_code}"

    def test_root_content_type_html(self, fe_client):
        """GET / should respond with HTML content-type."""
        resp = fe_client.get("/")
        ct = resp.headers.get("content-type", "")
        assert "text/html" in ct, f"Expected text/html, got: {ct}"

    def test_root_contains_prmams_shell(self, fe_client):
        """GET / HTML should contain key SPA shell identifiers."""
        resp = fe_client.get("/")
        body = resp.text
        assert "PRMAMS" in body
        assert "app-shell" in body
        assert "view-container" in body

    def test_static_css_returns_200(self, fe_client):
        """GET /static/css/styles.css should return 200."""
        resp = fe_client.get("/static/css/styles.css")
        assert resp.status_code == 200, f"styles.css: got {resp.status_code}"

    def test_static_ui_js_returns_200(self, fe_client):
        """GET /static/js/ui.js should return 200."""
        resp = fe_client.get("/static/js/ui.js")
        assert resp.status_code == 200, f"ui.js: got {resp.status_code}"

    def test_static_dashboard_js_returns_200(self, fe_client):
        """GET /static/js/dashboard.js should return 200."""
        resp = fe_client.get("/static/js/dashboard.js")
        assert resp.status_code == 200, f"dashboard.js: got {resp.status_code}"

    def test_static_app_js_returns_200(self, fe_client):
        """GET /static/js/app.js should return 200."""
        resp = fe_client.get("/static/js/app.js")
        assert resp.status_code == 200, f"app.js: got {resp.status_code}"

    def test_static_projects_js_returns_200(self, fe_client):
        """GET /static/js/projects.js should return 200."""
        resp = fe_client.get("/static/js/projects.js")
        assert resp.status_code == 200, f"projects.js: got {resp.status_code}"

    def test_static_risks_js_returns_200(self, fe_client):
        """GET /static/js/risks.js should return 200."""
        resp = fe_client.get("/static/js/risks.js")
        assert resp.status_code == 200, f"risks.js: got {resp.status_code}"

    def test_static_heatmap_js_returns_200(self, fe_client):
        """GET /static/js/heatmap.js should return 200."""
        resp = fe_client.get("/static/js/heatmap.js")
        assert resp.status_code == 200, f"heatmap.js: got {resp.status_code}"

    def test_static_mitigations_js_returns_200(self, fe_client):
        """GET /static/js/mitigations.js should return 200."""
        resp = fe_client.get("/static/js/mitigations.js")
        assert resp.status_code == 200, f"mitigations.js: got {resp.status_code}"

    def test_static_analytics_js_returns_200(self, fe_client):
        """GET /static/js/analytics.js should return 200."""
        resp = fe_client.get("/static/js/analytics.js")
        assert resp.status_code == 200, f"analytics.js: got {resp.status_code}"

    def test_static_predictions_js_returns_200(self, fe_client):
        """GET /static/js/predictions.js should return 200."""
        resp = fe_client.get("/static/js/predictions.js")
        assert resp.status_code == 200, f"predictions.js: got {resp.status_code}"

    def test_static_reports_js_returns_200(self, fe_client):
        """GET /static/js/reports.js should return 200."""
        resp = fe_client.get("/static/js/reports.js")
        assert resp.status_code == 200, f"reports.js: got {resp.status_code}"

    def test_api_endpoints_still_work(self, fe_client):
        """Ensure /api/health and /api/metadata still return 200 (regression guard)."""
        assert fe_client.get("/api/health").status_code == 200
        assert fe_client.get("/api/metadata").status_code == 200

    def test_docs_still_accessible(self, fe_client):
        """FastAPI /docs should remain accessible."""
        resp = fe_client.get("/docs")
        assert resp.status_code == 200
