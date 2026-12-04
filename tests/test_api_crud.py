"""
tests/test_api_crud.py
----------------------
Isolated API tests for PRMAMS Phase 2 endpoints.

A temporary SQLite database is used for every test session so that
data/prmams.db is never modified.  The override is injected via
monkeypatching app.db.database.DB_PATH before the FastAPI app is imported
by the TestClient.
"""

from __future__ import annotations

import os
import sqlite3
import tempfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

# ---------------------------------------------------------------------------
# Fixture: wire the app to a fresh temporary database
# ---------------------------------------------------------------------------

@pytest.fixture(scope="session")
def tmp_db(tmp_path_factory):
    """Create an isolated SQLite database for the whole test session."""
    db_file = tmp_path_factory.mktemp("db") / "test_prmams.db"
    return db_file


@pytest.fixture(scope="session")
def client(tmp_db):
    """Return a TestClient whose app uses the temporary database, authenticated as admin."""
    import app.db.database as _db_mod

    # Redirect DB_PATH before importing main (and therefore the routers)
    _db_mod.DB_PATH = tmp_db

    # Also seed data into the temp db so Phase 1-style counts are non-zero
    from app.db.schema import create_all_tables
    from app.db.seed_data import seed_database

    create_all_tables()
    seed_database(force=True)

    from app.main import app as fastapi_app

    with TestClient(fastapi_app, raise_server_exceptions=True) as c:
        # Obtain an admin token for all protected API calls
        resp = c.post("/api/auth/login", json={"username": "admin", "password": "Admin@123"})
        assert resp.status_code == 200, f"Admin login failed in fixture: {resp.text}"
        token = resp.json()["access_token"]
        c.headers.update({"Authorization": f"Bearer {token}"})
        yield c


# ===========================================================================
# 1. System endpoints
# ===========================================================================

class TestSystemEndpoints:
    def test_health_ok(self, client):
        r = client.get("/api/health")
        assert r.status_code == 200
        data = r.json()
        assert data["status"] == "ok"
        assert data["database"] == "connected"

    def test_metadata_has_live_counts(self, client):
        r = client.get("/api/metadata")
        assert r.status_code == 200
        data = r.json()
        assert "live_counts" in data
        counts = data["live_counts"]
        assert counts["projects"]    == 40
        assert counts["risks"]       == 240
        assert counts["mitigations"] == 130
        assert counts["risk_history"] > 0

    def test_metadata_has_dataset_info(self, client):
        r = client.get("/api/metadata")
        data = r.json()
        assert "dataset_metadata" in data
        meta = data["dataset_metadata"]
        assert meta["source_type"] == "synthetic"


# ===========================================================================
# 2. Projects CRUD
# ===========================================================================

class TestProjectsCRUD:

    def test_list_projects_returns_40(self, client):
        r = client.get("/api/projects/")
        assert r.status_code == 200
        projects = r.json()
        assert len(projects) == 40

    def test_project_has_aggregate_stats(self, client):
        r = client.get("/api/projects/")
        p = r.json()[0]
        for key in ("total_risks", "critical_risks", "high_risks",
                    "avg_risk_score", "total_exposure",
                    "mitigation_completion_rate"):
            assert key in p, f"Missing aggregate key: {key}"

    def test_create_project_generates_id(self, client):
        payload = {
            "project_name":             "Test Project Alpha",
            "description":              "An auto-generated test project",
            "department":               "Engineering",
            "project_manager":          "Jane Doe",
            "start_date":               "2025-01-01",
            "expected_completion_date": "2025-12-31",
            "budget":                   50000.0,
            "status":                   "Active",
            "priority":                 "High",
        }
        r = client.post("/api/projects/", json=payload)
        assert r.status_code == 201
        data = r.json()
        assert data["project_id"].startswith("PRJ-")
        assert data["project_name"] == "Test Project Alpha"

    def test_create_project_is_immediately_queryable(self, client):
        # Create then fetch
        payload = {
            "project_name":             "Query Me Now",
            "department":               "Finance",
            "project_manager":          "Bob Smith",
            "start_date":               "2025-02-01",
            "expected_completion_date": "2025-11-30",
            "budget":                   10000.0,
            "status":                   "Planning",
            "priority":                 "Medium",
        }
        create_r = client.post("/api/projects/", json=payload)
        new_id = create_r.json()["project_id"]

        fetch_r = client.get(f"/api/projects/{new_id}")
        assert fetch_r.status_code == 200
        assert fetch_r.json()["project_name"] == "Query Me Now"

    def test_get_project_404(self, client):
        r = client.get("/api/projects/PRJ-9999")
        assert r.status_code == 404

    def test_update_project(self, client):
        # Use the first created project (PRJ-041)
        r = client.put("/api/projects/PRJ-041", json={"status": "On Hold"})
        assert r.status_code == 200
        assert r.json()["status"] == "On Hold"

    def test_update_project_404(self, client):
        r = client.put("/api/projects/PRJ-9999", json={"status": "Active"})
        assert r.status_code == 404

    def test_delete_project_cascades(self, client):
        # Create a project, add a risk, then delete — verify risk is gone
        prj_r = client.post("/api/projects/", json={
            "project_name":             "To Be Deleted",
            "department":               "IT",
            "project_manager":          "Alice",
            "start_date":               "2025-01-01",
            "expected_completion_date": "2025-06-30",
            "budget":                   1000.0,
            "status":                   "Planning",
            "priority":                 "Low",
        })
        prj_id = prj_r.json()["project_id"]

        risk_r = client.post("/api/risks/", json={
            "project_id":          prj_id,
            "title":               "Cascade Risk",
            "category":            "Technical",
            "probability":         3,
            "impact":              3,
            "risk_owner":          "Owner",
            "identification_date": "2025-01-10",
            "status":              "Open",
        })
        risk_id = risk_r.json()["risk_id"]

        del_r = client.delete(f"/api/projects/{prj_id}")
        assert del_r.status_code == 200

        # Risk should be gone (cascaded)
        assert client.get(f"/api/risks/{risk_id}").status_code == 404

    def test_delete_project_404(self, client):
        r = client.delete("/api/projects/PRJ-9999")
        assert r.status_code == 404

    def test_search_projects(self, client):
        r = client.get("/api/projects/?search=Test+Project+Alpha")
        assert r.status_code == 200
        results = r.json()
        assert any("Test Project Alpha" in p["project_name"] for p in results)

    def test_filter_projects_by_status(self, client):
        r = client.get("/api/projects/?status=Active")
        assert r.status_code == 200
        for p in r.json():
            assert p["status"] == "Active"

    def test_sort_projects_by_budget_desc(self, client):
        r = client.get("/api/projects/?sort_by=budget&sort_dir=desc")
        assert r.status_code == 200
        budgets = [p["budget"] for p in r.json()]
        assert budgets == sorted(budgets, reverse=True)

    def test_invalid_status_returns_422(self, client):
        r = client.post("/api/projects/", json={
            "project_name":             "Bad Status",
            "department":               "IT",
            "project_manager":          "X",
            "start_date":               "2025-01-01",
            "expected_completion_date": "2025-12-31",
            "budget":                   100.0,
            "status":                   "Flying",    # invalid
            "priority":                 "High",
        })
        assert r.status_code == 422


# ===========================================================================
# 3. Risks CRUD
# ===========================================================================

class TestRisksCRUD:

    # Helper: grab a valid project_id from the seeded data
    def _first_project_id(self, client) -> str:
        return client.get("/api/projects/?sort_by=project_id").json()[0]["project_id"]

    def test_list_risks(self, client):
        r = client.get("/api/risks/")
        assert r.status_code == 200
        assert len(r.json()) >= 240

    def test_create_risk_auto_scores(self, client):
        prj_id = self._first_project_id(client)
        r = client.post("/api/risks/", json={
            "project_id":          prj_id,
            "title":               "Scoring Test Risk",
            "category":            "Financial",
            "probability":         4,
            "impact":              3,
            "risk_owner":          "Tester",
            "identification_date": "2025-03-01",
            "status":              "Open",
        })
        assert r.status_code == 201
        d = r.json()
        assert d["risk_score"] == 12          # 4 * 3
        assert d["severity"]   == "High"      # 10-16 → High
        assert d["risk_id"].startswith("RSK-")

    def test_create_risk_logs_history(self, client):
        prj_id = self._first_project_id(client)
        r = client.post("/api/risks/", json={
            "project_id":          prj_id,
            "title":               "History Test Risk",
            "category":            "Security",
            "probability":         2,
            "impact":              2,
            "risk_owner":          "Owner",
            "identification_date": "2025-04-01",
            "status":              "Open",
        })
        risk_id = r.json()["risk_id"]
        detail  = client.get(f"/api/risks/{risk_id}").json()
        assert len(detail["history"]) >= 1

    def test_update_risk_recomputes_score(self, client):
        prj_id = self._first_project_id(client)
        create_r = client.post("/api/risks/", json={
            "project_id":          prj_id,
            "title":               "Update Score Risk",
            "category":            "Technical",
            "probability":         1,
            "impact":              1,
            "risk_owner":          "Owner",
            "identification_date": "2025-05-01",
            "status":              "Open",
        })
        risk_id = create_r.json()["risk_id"]

        upd_r = client.put(f"/api/risks/{risk_id}", json={"probability": 5, "impact": 5})
        assert upd_r.status_code == 200
        d = upd_r.json()
        assert d["risk_score"] == 25
        assert d["severity"]   == "Critical"

    def test_update_risk_logs_history_on_score_change(self, client):
        prj_id = self._first_project_id(client)
        create_r = client.post("/api/risks/", json={
            "project_id":          prj_id,
            "title":               "History Log Risk",
            "category":            "Compliance",
            "probability":         2,
            "impact":              2,
            "risk_owner":          "Owner",
            "identification_date": "2025-05-01",
            "status":              "Open",
        })
        risk_id = create_r.json()["risk_id"]
        client.put(f"/api/risks/{risk_id}", json={"probability": 4})
        detail = client.get(f"/api/risks/{risk_id}").json()
        # Should have initial + score-change history entry
        assert len(detail["history"]) >= 2

    def test_get_risk_404(self, client):
        assert client.get("/api/risks/RSK-9999").status_code == 404

    def test_delete_risk_404(self, client):
        assert client.delete("/api/risks/RSK-9999").status_code == 404

    def test_invalid_probability_returns_422(self, client):
        prj_id = self._first_project_id(client)
        r = client.post("/api/risks/", json={
            "project_id":          prj_id,
            "title":               "Bad Prob",
            "category":            "Financial",
            "probability":         6,              # invalid
            "impact":              3,
            "risk_owner":          "Owner",
            "identification_date": "2025-01-01",
            "status":              "Open",
        })
        assert r.status_code == 422

    def test_invalid_impact_returns_422(self, client):
        prj_id = self._first_project_id(client)
        r = client.post("/api/risks/", json={
            "project_id":          prj_id,
            "title":               "Bad Impact",
            "category":            "Financial",
            "probability":         3,
            "impact":              0,              # invalid
            "risk_owner":          "Owner",
            "identification_date": "2025-01-01",
            "status":              "Open",
        })
        assert r.status_code == 422

    def test_filter_risks_by_category(self, client):
        r = client.get("/api/risks/?category=Financial")
        assert r.status_code == 200
        for item in r.json():
            assert item["category"] == "Financial"

    def test_filter_risks_by_severity(self, client):
        r = client.get("/api/risks/?severity=Critical")
        assert r.status_code == 200
        for item in r.json():
            assert item["severity"] == "Critical"

    def test_risk_project_not_found_returns_404(self, client):
        r = client.post("/api/risks/", json={
            "project_id":          "PRJ-9999",
            "title":               "Orphan Risk",
            "category":            "Financial",
            "probability":         1,
            "impact":              1,
            "risk_owner":          "Nobody",
            "identification_date": "2025-01-01",
            "status":              "Open",
        })
        assert r.status_code == 404

    def test_risks_include_project_name(self, client):
        r = client.get("/api/risks/?sort_by=risk_id")
        items = r.json()
        assert all("project_name" in i for i in items[:5])


# ===========================================================================
# 4. Mitigations CRUD
# ===========================================================================

class TestMitigationsCRUD:

    def _create_risk(self, client) -> str:
        """Helper: create a minimal risk and return its risk_id."""
        prj_id = client.get("/api/projects/?sort_by=project_id").json()[0]["project_id"]
        r = client.post("/api/risks/", json={
            "project_id":          prj_id,
            "title":               "Mitigation Parent Risk",
            "category":            "Operational",
            "probability":         4,
            "impact":              4,
            "risk_owner":          "Owner",
            "identification_date": "2025-06-01",
            "status":              "Open",
        })
        return r.json()["risk_id"]

    def test_list_mitigations(self, client):
        r = client.get("/api/mitigations/")
        assert r.status_code == 200
        assert len(r.json()) >= 130

    def test_create_mitigation_computes_residuals(self, client):
        risk_id = self._create_risk(client)
        r = client.post("/api/mitigations/", json={
            "risk_id":             risk_id,
            "action_title":        "Apply Patch",
            "assigned_to":         "Ops Team",
            "deadline":            "2026-12-31",
            "progress":            0,
            "status":              "Pending",
            "effectiveness_score": 50,
        })
        assert r.status_code == 201
        d = r.json()
        assert d["mitigation_id"].startswith("MIT-")
        # With effectiveness=50%, prob=4, impact=4 → ceil(4*0.5)=2, residual_score=4
        assert d["residual_probability"] == 2
        assert d["residual_impact"]      == 2
        assert d["residual_risk_score"]  == 4

    def test_update_mitigation_recalculates_residuals(self, client):
        risk_id = self._create_risk(client)
        create_r = client.post("/api/mitigations/", json={
            "risk_id":             risk_id,
            "action_title":        "Initial Mitigation",
            "assigned_to":         "Team A",
            "deadline":            "2026-12-31",
            "progress":            10,
            "status":              "In Progress",
            "effectiveness_score": 0,
        })
        mit_id = create_r.json()["mitigation_id"]

        upd_r = client.put(f"/api/mitigations/{mit_id}", json={"effectiveness_score": 100})
        assert upd_r.status_code == 200
        d = upd_r.json()
        # 100% effectiveness → residual clamped to 1
        assert d["residual_probability"] == 1
        assert d["residual_impact"]      == 1
        assert d["residual_risk_score"]  == 1

    def test_get_mitigation_404(self, client):
        assert client.get("/api/mitigations/MIT-9999").status_code == 404

    def test_delete_mitigation_404(self, client):
        assert client.delete("/api/mitigations/MIT-9999").status_code == 404

    def test_invalid_effectiveness_422(self, client):
        risk_id = self._create_risk(client)
        r = client.post("/api/mitigations/", json={
            "risk_id":             risk_id,
            "action_title":        "Bad Effectiveness",
            "assigned_to":         "Team",
            "deadline":            "2026-12-31",
            "progress":            0,
            "status":              "Pending",
            "effectiveness_score": 150,            # invalid
        })
        assert r.status_code == 422

    def test_risk_not_found_returns_404(self, client):
        r = client.post("/api/mitigations/", json={
            "risk_id":             "RSK-9999",
            "action_title":        "Orphan",
            "assigned_to":         "Nobody",
            "deadline":            "2026-12-31",
            "progress":            0,
            "status":              "Pending",
            "effectiveness_score": 0,
        })
        assert r.status_code == 404

    def test_filter_mitigations_by_status(self, client):
        r = client.get("/api/mitigations/?status=Completed")
        assert r.status_code == 200
        for m in r.json():
            assert m["status"] == "Completed"

    def test_mitigations_include_risk_title(self, client):
        r = client.get("/api/mitigations/?sort_by=mitigation_id")
        items = r.json()
        assert all("risk_title" in i for i in items[:5])

    def test_delete_mitigation(self, client):
        risk_id = self._create_risk(client)
        create_r = client.post("/api/mitigations/", json={
            "risk_id":             risk_id,
            "action_title":        "To Delete",
            "assigned_to":         "Team",
            "deadline":            "2026-12-31",
            "progress":            0,
            "status":              "Pending",
            "effectiveness_score": 0,
        })
        mit_id = create_r.json()["mitigation_id"]
        del_r  = client.delete(f"/api/mitigations/{mit_id}")
        assert del_r.status_code == 200
        assert client.get(f"/api/mitigations/{mit_id}").status_code == 404
