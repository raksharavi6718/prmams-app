"""
tests/test_db_seed.py
---------------------
Automated verification suite for the PRMAMS synthetic dataset.

Run with:
    pytest tests/test_db_seed.py -v

All six assertion groups from the specification are covered.
"""

import json
import pytest

from app.db.database import compute_risk_score, compute_severity, get_connection
from app.db.seed_data import seed_database

# ── Fixture: seed once for the entire test session ───────────────────────────

@pytest.fixture(scope="session", autouse=True)
def seeded_db():
    """Ensure the database is seeded before any test runs."""
    seed_database(force=True)


# ── Helper ───────────────────────────────────────────────────────────────────

def query(sql: str, params=()):
    with get_connection() as conn:
        return conn.execute(sql, params).fetchall()

def scalar(sql: str, params=()):
    with get_connection() as conn:
        return conn.execute(sql, params).fetchone()[0]


# ── 1. Record counts ─────────────────────────────────────────────────────────

class TestRecordCounts:
    def test_project_count(self):
        assert scalar("SELECT COUNT(*) FROM projects") == 40

    def test_risk_count(self):
        assert scalar("SELECT COUNT(*) FROM risks") == 240

    def test_mitigation_count(self):
        assert scalar("SELECT COUNT(*) FROM mitigations") == 130

    def test_risk_history_exists(self):
        assert scalar("SELECT COUNT(*) FROM risk_history") > 0


# ── 2. Zero orphaned foreign keys ────────────────────────────────────────────

class TestForeignKeyIntegrity:
    def test_no_orphaned_risks(self):
        """Every risk.project_id must reference an existing project."""
        orphans = scalar(
            """SELECT COUNT(*) FROM risks r
               WHERE NOT EXISTS (
                   SELECT 1 FROM projects p WHERE p.project_id = r.project_id
               )"""
        )
        assert orphans == 0

    def test_no_orphaned_mitigations(self):
        """Every mitigation.risk_id must reference an existing risk."""
        orphans = scalar(
            """SELECT COUNT(*) FROM mitigations m
               WHERE NOT EXISTS (
                   SELECT 1 FROM risks r WHERE r.risk_id = m.risk_id
               )"""
        )
        assert orphans == 0

    def test_no_orphaned_history(self):
        """Every risk_history.risk_id must reference an existing risk."""
        orphans = scalar(
            """SELECT COUNT(*) FROM risk_history h
               WHERE NOT EXISTS (
                   SELECT 1 FROM risks r WHERE r.risk_id = h.risk_id
               )"""
        )
        assert orphans == 0


# ── 3. Exact risk_score and valid severity ────────────────────────────────────

class TestScoringAccuracy:
    def test_all_risk_scores_exact(self):
        """risk_score must equal probability * impact for every row."""
        bad = scalar(
            "SELECT COUNT(*) FROM risks WHERE risk_score != probability * impact"
        )
        assert bad == 0, f"{bad} risks have incorrect risk_score"

    def test_all_risk_severities_correct(self):
        """Severity label must match the band for every row."""
        rows = query("SELECT risk_score, severity FROM risks")
        for row in rows:
            expected = compute_severity(row["risk_score"])
            assert row["severity"] == expected, (
                f"risk_score={row['risk_score']} expected severity={expected} "
                f"but got {row['severity']}"
            )

    def test_all_residual_scores_exact(self):
        """residual_risk_score must equal residual_probability * residual_impact."""
        bad = scalar(
            """SELECT COUNT(*) FROM mitigations
               WHERE residual_risk_score != residual_probability * residual_impact"""
        )
        assert bad == 0, f"{bad} mitigations have incorrect residual_risk_score"

    def test_history_scores_exact(self):
        """Historical risk_score must equal probability * impact."""
        bad = scalar(
            "SELECT COUNT(*) FROM risk_history WHERE risk_score != probability * impact"
        )
        assert bad == 0, f"{bad} history rows have incorrect risk_score"


# ── 4. All 8 categories and 4 mitigation statuses present ────────────────────

class TestCoverage:
    EXPECTED_CATEGORIES = {
        "Financial", "Technical", "Operational", "Resource",
        "Schedule", "Security", "Environmental", "Compliance",
    }
    EXPECTED_MIT_STATUSES = {"Pending", "In Progress", "Completed", "Overdue"}

    def test_all_risk_categories_present(self):
        rows = query("SELECT DISTINCT category FROM risks")
        actual = {r["category"] for r in rows}
        missing = self.EXPECTED_CATEGORIES - actual
        assert not missing, f"Missing risk categories: {missing}"

    def test_all_mitigation_statuses_present(self):
        rows = query("SELECT DISTINCT status FROM mitigations")
        actual = {r["status"] for r in rows}
        missing = self.EXPECTED_MIT_STATUSES - actual
        assert not missing, f"Missing mitigation statuses: {missing}"


# ── 5. dataset_metadata marks data as synthetic with seed 42 ─────────────────

class TestDatasetMetadata:
    def test_synthetic_metadata_exists(self):
        row = query(
            "SELECT * FROM dataset_metadata WHERE source_type='synthetic' LIMIT 1"
        )
        assert len(row) == 1, "No synthetic dataset_metadata record found"

    def test_seed_is_42(self):
        seed = scalar(
            "SELECT seed FROM dataset_metadata WHERE source_type='synthetic' LIMIT 1"
        )
        assert seed == 42

    def test_label_correct(self):
        label = scalar(
            "SELECT label FROM dataset_metadata WHERE source_type='synthetic' LIMIT 1"
        )
        assert label == "Synthetic Enterprise Portfolio Dataset"

    def test_record_counts_json_valid(self):
        raw = scalar(
            "SELECT record_counts_json FROM dataset_metadata WHERE source_type='synthetic' LIMIT 1"
        )
        counts = json.loads(raw)
        assert counts["projects"]    == 40
        assert counts["risks"]       == 240
        assert counts["mitigations"] == 130
        assert counts["risk_history"] > 0


# ── 6. Re-seeding with force=False leaves counts unchanged ───────────────────

class TestIdempotency:
    def test_force_false_does_not_duplicate(self):
        # Counts before
        before_proj = scalar("SELECT COUNT(*) FROM projects")
        before_risk = scalar("SELECT COUNT(*) FROM risks")
        before_mit  = scalar("SELECT COUNT(*) FROM mitigations")

        seed_database(force=False)   # should be a no-op

        assert scalar("SELECT COUNT(*) FROM projects")   == before_proj
        assert scalar("SELECT COUNT(*) FROM risks")      == before_risk
        assert scalar("SELECT COUNT(*) FROM mitigations") == before_mit
