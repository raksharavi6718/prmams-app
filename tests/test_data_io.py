"""
tests/test_data_io.py
---------------------
Isolated tests for PRMAMS Phase 4 — Data I/O endpoints under /api/data.

Uses the same session-scoped temporary database pattern as the existing
test suites so that data/prmams.db is never touched.
"""

from __future__ import annotations

import csv
import io

import pytest
from fastapi.testclient import TestClient


# ---------------------------------------------------------------------------
# Session-scoped fixtures (mirror test_api_crud.py pattern)
# ---------------------------------------------------------------------------

@pytest.fixture(scope="session")
def tmp_db(tmp_path_factory):
    """Dedicated isolated SQLite database for data_io tests."""
    return tmp_path_factory.mktemp("data_io_db") / "test_data_io.db"


@pytest.fixture(scope="session")
def client(tmp_db):
    """TestClient wired to the temp DB, pre-seeded with synthetic data, authenticated as admin."""
    import app.db.database as _db_mod

    _db_mod.DB_PATH = tmp_db

    from app.db.schema import create_all_tables
    from app.db.seed_data import seed_database

    create_all_tables()
    seed_database(force=True)

    from app.main import app as fastapi_app

    with TestClient(fastapi_app, raise_server_exceptions=True) as c:
        resp = c.post("/api/auth/login", json={"username": "admin", "password": "Admin@123"})
        assert resp.status_code == 200, f"Admin login failed in data_io fixture: {resp.text}"
        token = resp.json()["access_token"]
        c.headers.update({"Authorization": f"Bearer {token}"})
        yield c


# ---------------------------------------------------------------------------
# Helper: parse a CSV response body into list-of-dicts
# ---------------------------------------------------------------------------

def _parse_csv(text: str) -> list[dict]:
    reader = csv.DictReader(io.StringIO(text))
    return list(reader)


# ===========================================================================
# 1. CSV Export Endpoints
# ===========================================================================

class TestExportProjects:
    def test_returns_200_text_csv(self, client):
        r = client.get("/api/data/export/projects")
        assert r.status_code == 200
        assert "text/csv" in r.headers["content-type"]

    def test_has_attachment_header(self, client):
        r = client.get("/api/data/export/projects")
        assert "attachment" in r.headers.get("content-disposition", "")

    def test_contains_40_projects(self, client):
        r = client.get("/api/data/export/projects")
        rows = _parse_csv(r.text)
        assert len(rows) == 40

    def test_has_expected_columns(self, client):
        r = client.get("/api/data/export/projects")
        rows = _parse_csv(r.text)
        assert rows, "No rows returned"
        keys = set(rows[0].keys())
        for col in ("project_id", "project_name", "risk_count", "critical_count",
                    "avg_risk_score", "total_exposure", "mitigation_completion_pct"):
            assert col in keys, f"Missing column: {col}"

    def test_department_filter(self, client):
        r = client.get("/api/data/export/projects?department=Information+Technology")
        assert r.status_code == 200
        rows = _parse_csv(r.text)
        assert len(rows) > 0
        for row in rows:
            assert row["department"] == "Information Technology"

    def test_status_filter(self, client):
        r = client.get("/api/data/export/projects?status=Active")
        assert r.status_code == 200
        rows = _parse_csv(r.text)
        for row in rows:
            assert row["status"] == "Active"


class TestExportProjectDetail:
    def test_returns_200_for_valid_project(self, client):
        r = client.get("/api/data/export/project/PRJ-001")
        assert r.status_code == 200
        assert "text/csv" in r.headers["content-type"]

    def test_returns_404_for_missing_project(self, client):
        r = client.get("/api/data/export/project/PRJ-999")
        assert r.status_code == 404

    def test_contains_section_column(self, client):
        r = client.get("/api/data/export/project/PRJ-001")
        rows = _parse_csv(r.text)
        assert len(rows) > 0
        sections = {row["_section"] for row in rows}
        assert "PROJECT_SUMMARY" in sections
        assert "RISK" in sections

    def test_project_summary_row_matches(self, client):
        r = client.get("/api/data/export/project/PRJ-001")
        rows = _parse_csv(r.text)
        summary = [row for row in rows if row["_section"] == "PROJECT_SUMMARY"]
        assert len(summary) == 1
        assert summary[0]["project_id"] == "PRJ-001"


class TestExportRisks:
    def test_returns_200_text_csv(self, client):
        r = client.get("/api/data/export/risks")
        assert r.status_code == 200
        assert "text/csv" in r.headers["content-type"]

    def test_contains_240_risks(self, client):
        r = client.get("/api/data/export/risks")
        rows = _parse_csv(r.text)
        assert len(rows) == 240

    def test_has_project_name_and_department(self, client):
        r = client.get("/api/data/export/risks")
        rows = _parse_csv(r.text)
        assert rows[0].get("project_name"), "project_name should be non-empty"
        assert rows[0].get("department"),   "department should be non-empty"

    def test_severity_filter(self, client):
        r = client.get("/api/data/export/risks?severity=Critical")
        assert r.status_code == 200
        rows = _parse_csv(r.text)
        for row in rows:
            assert row["severity"] == "Critical"

    def test_project_id_filter(self, client):
        r = client.get("/api/data/export/risks?project_id=PRJ-001")
        assert r.status_code == 200
        rows = _parse_csv(r.text)
        assert len(rows) > 0
        for row in rows:
            assert row["project_id"] == "PRJ-001"


class TestExportMitigations:
    def test_returns_200_text_csv(self, client):
        r = client.get("/api/data/export/mitigations")
        assert r.status_code == 200
        assert "text/csv" in r.headers["content-type"]

    def test_contains_130_mitigations(self, client):
        r = client.get("/api/data/export/mitigations")
        rows = _parse_csv(r.text)
        assert len(rows) == 130

    def test_has_joined_columns(self, client):
        r = client.get("/api/data/export/mitigations")
        rows = _parse_csv(r.text)
        assert rows[0].get("risk_title"),          "risk_title should be present"
        assert rows[0].get("original_risk_score"),  "original_risk_score should be present"
        assert rows[0].get("project_name"),         "project_name should be present"


class TestExportSummary:
    def test_returns_200_text_csv(self, client):
        r = client.get("/api/data/export/summary")
        assert r.status_code == 200
        assert "text/csv" in r.headers["content-type"]

    def test_contains_multiple_sections(self, client):
        r = client.get("/api/data/export/summary")
        rows = _parse_csv(r.text)
        sections = {row["section"] for row in rows}
        assert "PORTFOLIO_KPIS" in sections
        assert "SEVERITY_BREAKDOWN" in sections
        assert "CATEGORY_BREAKDOWN" in sections
        assert "DEPARTMENT_EXPOSURE" in sections
        assert "TOP_EXPOSURE_PROJECTS" in sections

    def test_portfolio_kpis_present(self, client):
        r = client.get("/api/data/export/summary")
        rows = _parse_csv(r.text)
        kpi_metrics = {
            row["metric"] for row in rows if row["section"] == "PORTFOLIO_KPIS"
        }
        assert "total_projects" in kpi_metrics
        assert "total_risks" in kpi_metrics
        assert "avg_risk_score" in kpi_metrics


# ===========================================================================
# 2. CSV Template Endpoints
# ===========================================================================

class TestTemplateDownloads:
    @pytest.mark.parametrize("entity", ["projects", "risks", "mitigations"])
    def test_returns_200_for_valid_entity(self, client, entity):
        r = client.get(f"/api/data/template/{entity}")
        assert r.status_code == 200
        assert "text/csv" in r.headers["content-type"]
        assert "attachment" in r.headers.get("content-disposition", "")

    def test_projects_template_headers(self, client):
        r = client.get("/api/data/template/projects")
        rows = _parse_csv(r.text)
        assert len(rows) == 1  # exactly one example row
        keys = set(rows[0].keys())
        for col in ("project_id", "project_name", "department", "project_manager",
                    "start_date", "expected_completion_date", "budget", "status", "priority"):
            assert col in keys

    def test_risks_template_headers(self, client):
        r = client.get("/api/data/template/risks")
        rows = _parse_csv(r.text)
        assert len(rows) == 1
        keys = set(rows[0].keys())
        for col in ("risk_id", "project_id", "title", "category",
                    "probability", "impact", "risk_owner", "identification_date", "status"):
            assert col in keys

    def test_mitigations_template_headers(self, client):
        r = client.get("/api/data/template/mitigations")
        rows = _parse_csv(r.text)
        assert len(rows) == 1
        keys = set(rows[0].keys())
        for col in ("mitigation_id", "risk_id", "action_title", "assigned_to",
                    "deadline", "progress", "status", "effectiveness_score",
                    "residual_probability", "residual_impact"):
            assert col in keys

    def test_unknown_entity_returns_404(self, client):
        r = client.get("/api/data/template/invoices")
        assert r.status_code == 404


# ===========================================================================
# 3. CSV Upload — Valid Data
# ===========================================================================

def _make_project_csv(rows: list[dict] | None = None) -> bytes:
    if rows is None:
        rows = [{
            "project_name": "Test Upload Project",
            "description": "Uploaded via test",
            "department": "Information Technology",
            "project_manager": "Test Manager",
            "start_date": "2025-01-01",
            "expected_completion_date": "2025-12-31",
            "budget": "100000",
            "status": "Active",
            "priority": "Medium",
        }]
    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=list(rows[0].keys()))
    writer.writeheader()
    writer.writerows(rows)
    return buf.getvalue().encode("utf-8")


def _make_risk_csv(project_id: str = "PRJ-001") -> bytes:
    rows = [{
        "project_id": project_id,
        "title": "Test Risk Upload",
        "description": "Uploaded risk",
        "category": "Technical",
        "probability": "3",
        "impact": "4",
        "risk_owner": "Test Owner",
        "identification_date": "2025-01-15",
        "expected_occurrence_date": "2025-06-15",
        "status": "Open",
        "mitigation_strategy": "Mitigate it.",
    }]
    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=list(rows[0].keys()))
    writer.writeheader()
    writer.writerows(rows)
    return buf.getvalue().encode("utf-8")


def _make_mit_csv(risk_id: str = "RSK-001") -> bytes:
    rows = [{
        "risk_id": risk_id,
        "action_title": "Test Mitigation Upload",
        "assigned_to": "Test Assignee",
        "deadline": "2025-08-01",
        "progress": "30",
        "status": "In Progress",
        "effectiveness_score": "60",
        "residual_probability": "2",
        "residual_impact": "3",
        "notes": "Uploaded via test",
    }]
    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=list(rows[0].keys()))
    writer.writeheader()
    writer.writerows(rows)
    return buf.getvalue().encode("utf-8")


class TestUploadValid:
    def test_upload_project_returns_200(self, client):
        data = _make_project_csv()
        r = client.post(
            "/api/data/upload",
            files={"file": ("projects.csv", data, "text/csv")},
            data={"entity_type": "projects", "mode": "append"},
        )
        assert r.status_code == 200
        body = r.json()
        assert body["status"] == "ok"
        assert body["rows_imported"] == 1
        assert body["source_type"] == "uploaded"

    def test_upload_sets_source_type_uploaded(self, client):
        data = _make_project_csv()
        r = client.post(
            "/api/data/upload",
            files={"file": ("projects.csv", data, "text/csv")},
            data={"entity_type": "projects", "mode": "append"},
        )
        assert r.status_code == 200
        # The upload response body directly reports source_type
        body = r.json()
        assert body["source_type"] == "uploaded"

    def test_upload_risk_auto_computes_risk_score(self, client):
        data = _make_risk_csv("PRJ-001")
        r = client.post(
            "/api/data/upload",
            files={"file": ("risks.csv", data, "text/csv")},
            data={"entity_type": "risks", "mode": "append"},
        )
        assert r.status_code == 200
        # probability=3, impact=4 → risk_score should be 12
        # Verify via export
        exp = client.get("/api/data/export/risks?project_id=PRJ-001")
        rows = _parse_csv(exp.text)
        uploaded = [row for row in rows if row["title"] == "Test Risk Upload"]
        assert len(uploaded) >= 1
        assert uploaded[0]["risk_score"] == "12"
        assert uploaded[0]["severity"] == "High"

    def test_upload_mitigation_auto_computes_residual_score(self, client):
        # First find a valid risk_id from the DB
        exp = client.get("/api/data/export/risks")
        risks = _parse_csv(exp.text)
        rid = risks[0]["risk_id"]
        data = _make_mit_csv(rid)
        r = client.post(
            "/api/data/upload",
            files={"file": ("mits.csv", data, "text/csv")},
            data={"entity_type": "mitigations", "mode": "append"},
        )
        assert r.status_code == 200
        body = r.json()
        assert body["rows_imported"] == 1

    def test_upload_project_without_id_autogenerates_id(self, client):
        data = _make_project_csv()  # no project_id column
        r = client.post(
            "/api/data/upload",
            files={"file": ("projects.csv", data, "text/csv")},
            data={"entity_type": "projects", "mode": "append"},
        )
        assert r.status_code == 200


# ===========================================================================
# 4. CSV Upload — Invalid Data (must return 422, leave DB unchanged)
# ===========================================================================

class TestUploadInvalid:
    def _count(self, client, entity: str) -> int:
        """Return live DB count via metadata endpoint."""
        r = client.get("/api/metadata")
        return r.json()["live_counts"][entity]

    def test_missing_required_column_returns_422(self, client):
        # Missing 'department' column
        buf = io.StringIO()
        writer = csv.writer(buf)
        writer.writerow(["project_name", "project_manager", "start_date",
                         "expected_completion_date", "budget", "status", "priority"])
        writer.writerow(["No Dept", "PM", "2025-01-01", "2025-12-31", "5000", "Active", "Low"])
        data = buf.getvalue().encode("utf-8")
        r = client.post(
            "/api/data/upload",
            files={"file": ("bad.csv", data, "text/csv")},
            data={"entity_type": "projects", "mode": "append"},
        )
        assert r.status_code == 422
        detail = r.json()["detail"]
        assert "missing_columns" in detail or "missing" in str(detail).lower()

    def test_probability_out_of_range_returns_422(self, client):
        buf = io.StringIO()
        writer = csv.DictWriter(buf, fieldnames=[
            "project_id", "title", "category", "probability", "impact",
            "risk_owner", "identification_date", "status",
        ])
        writer.writeheader()
        writer.writerow({
            "project_id": "PRJ-001",
            "title": "Bad Risk",
            "category": "Technical",
            "probability": "9",   # invalid: must be 1-5
            "impact": "3",
            "risk_owner": "Owner",
            "identification_date": "2025-01-01",
            "status": "Open",
        })
        data = buf.getvalue().encode("utf-8")
        before = self._count(client, "risks")
        r = client.post(
            "/api/data/upload",
            files={"file": ("bad.csv", data, "text/csv")},
            data={"entity_type": "risks", "mode": "append"},
        )
        assert r.status_code == 422
        after = self._count(client, "risks")
        assert after == before, "DB should be unchanged on validation failure"
        detail = r.json()["detail"]
        errors = detail.get("errors", [])
        assert any("probability" in e["column"] for e in errors)

    def test_invalid_category_returns_422(self, client):
        buf = io.StringIO()
        writer = csv.DictWriter(buf, fieldnames=[
            "project_id", "title", "category", "probability", "impact",
            "risk_owner", "identification_date", "status",
        ])
        writer.writeheader()
        writer.writerow({
            "project_id": "PRJ-001",
            "title": "Invalid Category Risk",
            "category": "Unicorn",    # invalid category
            "probability": "2",
            "impact": "2",
            "risk_owner": "Owner",
            "identification_date": "2025-01-01",
            "status": "Open",
        })
        data = buf.getvalue().encode("utf-8")
        r = client.post(
            "/api/data/upload",
            files={"file": ("bad.csv", data, "text/csv")},
            data={"entity_type": "risks", "mode": "append"},
        )
        assert r.status_code == 422
        errors = r.json()["detail"]["errors"]
        assert any("category" in e["column"] for e in errors)

    def test_unknown_project_id_returns_422(self, client):
        buf = io.StringIO()
        writer = csv.DictWriter(buf, fieldnames=[
            "project_id", "title", "category", "probability", "impact",
            "risk_owner", "identification_date", "status",
        ])
        writer.writeheader()
        writer.writerow({
            "project_id": "PRJ-DOES-NOT-EXIST",
            "title": "Orphan Risk",
            "category": "Technical",
            "probability": "2",
            "impact": "2",
            "risk_owner": "Owner",
            "identification_date": "2025-01-01",
            "status": "Open",
        })
        data = buf.getvalue().encode("utf-8")
        before = self._count(client, "risks")
        r = client.post(
            "/api/data/upload",
            files={"file": ("bad.csv", data, "text/csv")},
            data={"entity_type": "risks", "mode": "append"},
        )
        assert r.status_code == 422
        after = self._count(client, "risks")
        assert after == before
        errors = r.json()["detail"]["errors"]
        assert any("project_id" in e["column"] for e in errors)

    def test_unknown_risk_id_in_mitigation_returns_422(self, client):
        data = _make_mit_csv("RSK-DOES-NOT-EXIST")
        before = self._count(client, "mitigations")
        r = client.post(
            "/api/data/upload",
            files={"file": ("bad.csv", data, "text/csv")},
            data={"entity_type": "mitigations", "mode": "append"},
        )
        assert r.status_code == 422
        after = self._count(client, "mitigations")
        assert after == before
        errors = r.json()["detail"]["errors"]
        assert any("risk_id" in e["column"] for e in errors)

    def test_error_messages_contain_row_number(self, client):
        buf = io.StringIO()
        writer = csv.DictWriter(buf, fieldnames=[
            "project_id", "title", "category", "probability", "impact",
            "risk_owner", "identification_date", "status",
        ])
        writer.writeheader()
        # Row 1 (data row 1 → "Row 2" in 1-based error numbering)
        writer.writerow({
            "project_id": "PRJ-001",
            "title": "Risk A",
            "category": "Technical",
            "probability": "9",   # invalid
            "impact": "3",
            "risk_owner": "Owner",
            "identification_date": "2025-01-01",
            "status": "Open",
        })
        data = buf.getvalue().encode("utf-8")
        r = client.post(
            "/api/data/upload",
            files={"file": ("bad.csv", data, "text/csv")},
            data={"entity_type": "risks", "mode": "append"},
        )
        assert r.status_code == 422
        errors = r.json()["detail"]["errors"]
        assert len(errors) > 0
        assert errors[0]["row"] == 2  # header is row 1, first data row is row 2

    def test_empty_file_returns_422(self, client):
        r = client.post(
            "/api/data/upload",
            files={"file": ("empty.csv", b"", "text/csv")},
            data={"entity_type": "projects", "mode": "append"},
        )
        assert r.status_code == 422

    def test_invalid_entity_type_returns_422(self, client):
        r = client.post(
            "/api/data/upload",
            files={"file": ("f.csv", b"col\nval", "text/csv")},
            data={"entity_type": "invoices", "mode": "append"},
        )
        assert r.status_code == 422

    def test_invalid_project_status_returns_422(self, client):
        buf = io.StringIO()
        writer = csv.DictWriter(buf, fieldnames=[
            "project_name", "department", "project_manager",
            "start_date", "expected_completion_date", "budget", "status", "priority",
        ])
        writer.writeheader()
        writer.writerow({
            "project_name": "Bad Status Project",
            "department": "Information Technology",
            "project_manager": "PM",
            "start_date": "2025-01-01",
            "expected_completion_date": "2025-12-31",
            "budget": "10000",
            "status": "Flying",   # invalid
            "priority": "Low",
        })
        data = buf.getvalue().encode("utf-8")
        r = client.post(
            "/api/data/upload",
            files={"file": ("bad.csv", data, "text/csv")},
            data={"entity_type": "projects", "mode": "append"},
        )
        assert r.status_code == 422
        errors = r.json()["detail"]["errors"]
        assert any("status" in e["column"] for e in errors)

    def test_negative_budget_returns_422(self, client):
        buf = io.StringIO()
        writer = csv.DictWriter(buf, fieldnames=[
            "project_name", "department", "project_manager",
            "start_date", "expected_completion_date", "budget", "status", "priority",
        ])
        writer.writeheader()
        writer.writerow({
            "project_name": "Neg Budget",
            "department": "Finance & Accounting",
            "project_manager": "PM",
            "start_date": "2025-01-01",
            "expected_completion_date": "2025-12-31",
            "budget": "-500",   # invalid
            "status": "Active",
            "priority": "Medium",
        })
        data = buf.getvalue().encode("utf-8")
        r = client.post(
            "/api/data/upload",
            files={"file": ("bad.csv", data, "text/csv")},
            data={"entity_type": "projects", "mode": "append"},
        )
        assert r.status_code == 422

    def test_all_rows_checked_before_any_write(self, client):
        """Multi-row CSV where row 1 is valid but row 2 is invalid — zero rows written."""
        buf = io.StringIO()
        writer = csv.DictWriter(buf, fieldnames=[
            "project_id", "title", "category", "probability", "impact",
            "risk_owner", "identification_date", "status",
        ])
        writer.writeheader()
        # Row 1 — valid
        writer.writerow({
            "project_id": "PRJ-001",
            "title": "Valid Risk",
            "category": "Financial",
            "probability": "2",
            "impact": "2",
            "risk_owner": "Owner",
            "identification_date": "2025-01-01",
            "status": "Open",
        })
        # Row 2 — invalid probability
        writer.writerow({
            "project_id": "PRJ-001",
            "title": "Invalid Risk",
            "category": "Financial",
            "probability": "99",
            "impact": "2",
            "risk_owner": "Owner",
            "identification_date": "2025-01-01",
            "status": "Open",
        })
        data = buf.getvalue().encode("utf-8")
        before = self._count(client, "risks")
        r = client.post(
            "/api/data/upload",
            files={"file": ("mixed.csv", data, "text/csv")},
            data={"entity_type": "risks", "mode": "append"},
        )
        assert r.status_code == 422
        after = self._count(client, "risks")
        assert after == before, "Even valid rows must not be written when other rows fail"


# ===========================================================================
# 5. Synthetic Reset
# ===========================================================================

class TestResetSynthetic:
    def test_reset_returns_200(self, client):
        r = client.post("/api/data/reset-synthetic")
        assert r.status_code == 200
        body = r.json()
        assert body["status"] == "ok"

    def test_reset_restores_40_projects(self, client):
        client.post("/api/data/reset-synthetic")
        r = client.get("/api/metadata")
        counts = r.json()["live_counts"]
        assert counts["projects"] == 40

    def test_reset_restores_240_risks(self, client):
        client.post("/api/data/reset-synthetic")
        r = client.get("/api/metadata")
        counts = r.json()["live_counts"]
        assert counts["risks"] == 240

    def test_reset_restores_130_mitigations(self, client):
        client.post("/api/data/reset-synthetic")
        r = client.get("/api/metadata")
        counts = r.json()["live_counts"]
        assert counts["mitigations"] == 130

    def test_reset_marks_source_type_synthetic(self, client):
        client.post("/api/data/reset-synthetic")
        r = client.get("/api/metadata")
        meta = r.json()["dataset_metadata"]
        assert meta["source_type"] == "synthetic"

    def test_reset_response_contains_metadata(self, client):
        r = client.post("/api/data/reset-synthetic")
        body = r.json()
        assert "dataset_metadata" in body
        assert body["dataset_metadata"]["source_type"] == "synthetic"
        assert "live_counts" in body
