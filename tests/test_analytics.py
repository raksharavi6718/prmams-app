"""
tests/test_analytics.py
-----------------------
Isolated analytics API tests for PRMAMS Phase 3.

Uses the same session-scoped temporary database approach as test_api_crud.py —
data/prmams.db is never touched.  The seeded dataset (40 projects, 240 risks,
130 mitigations) is loaded once per session.

Covers:
  1. Dashboard KPIs update dynamically after inserting a Critical risk.
  2. Deep analytics returns valid descriptive stats, correlations (no NaN),
     and new-vs-resolved counts.
  3. Smart insights reflect actual DB records.
  4. What-If simulation computes accurate scores without modifying SQLite.
  5. Predictions endpoint returns expected keys; gracefully returns
     ml_available=False on a tiny (<30 rows) dataset.
"""

from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest
from fastapi.testclient import TestClient


# ---------------------------------------------------------------------------
# Shared session-scoped fixture (temp DB + seeded app)
# ---------------------------------------------------------------------------

@pytest.fixture(scope="session")
def tmp_db(tmp_path_factory):
    """Isolated SQLite database for the whole analytics test session."""
    return tmp_path_factory.mktemp("analytics_db") / "test_analytics.db"


@pytest.fixture(scope="session")
def client(tmp_db):
    """TestClient backed by the temporary database, seeded with synthetic data, authenticated as admin."""
    import app.db.database as _db_mod
    _db_mod.DB_PATH = tmp_db

    from app.db.schema import create_all_tables
    from app.db.seed_data import seed_database

    create_all_tables()
    seed_database(force=True)

    from app.main import app as fastapi_app

    with TestClient(fastapi_app, raise_server_exceptions=True) as c:
        resp = c.post("/api/auth/login", json={"username": "admin", "password": "Admin@123"})
        assert resp.status_code == 200, f"Admin login failed in analytics fixture: {resp.text}"
        token = resp.json()["access_token"]
        c.headers.update({"Authorization": f"Bearer {token}"})
        yield c


# ---------------------------------------------------------------------------
# Tiny DB fixture — used ONLY for the ml_available=False test
# ---------------------------------------------------------------------------

@pytest.fixture(scope="module")
def tiny_db(tmp_path_factory):
    """A minimal database with <30 risks so the predictor returns ml_available=False."""
    db_file = tmp_path_factory.mktemp("tiny_db") / "tiny.db"

    import app.db.database as _db_mod
    original_path = _db_mod.DB_PATH
    _db_mod.DB_PATH = db_file

    from app.db.schema import create_all_tables
    create_all_tables()

    # Insert one project and 5 risks (well below MIN_SAMPLES=30)
    conn = sqlite3.connect(str(db_file))
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("""
        INSERT INTO projects (project_id, project_name, department, project_manager,
            start_date, expected_completion_date, budget, status, priority)
        VALUES ('PRJ-T01','Tiny Project','IT','Alice',
                '2024-01-01','2025-01-01',100000,'Active','High')
    """)
    for i in range(1, 6):
        conn.execute(f"""
            INSERT INTO risks (risk_id, project_id, title, category, probability, impact,
                risk_score, severity, risk_owner, identification_date, status)
            VALUES ('RSK-T0{i}','PRJ-T01','Risk {i}','Technical',3,3,9,'Medium',
                    'Alice','2024-01-01','Open')
        """)
    conn.commit()
    conn.close()

    yield db_file

    # Restore original path so other fixtures are unaffected
    _db_mod.DB_PATH = original_path


@pytest.fixture(scope="module")
def tiny_client(tiny_db):
    """TestClient backed by the tiny database (< 30 risks)."""
    import app.db.database as _db_mod
    _db_mod.DB_PATH = tiny_db

    # Seed users into the tiny DB so auth works
    from app.db.seed_data import _seed_users
    _seed_users()

    # Re-import main to pick up the new DB_PATH
    import importlib
    import app.main as _main_mod
    importlib.reload(_main_mod)
    from app.main import app as fastapi_app

    with TestClient(fastapi_app, raise_server_exceptions=False) as c:
        resp = c.post("/api/auth/login", json={"username": "admin", "password": "Admin@123"})
        assert resp.status_code == 200, f"Admin login failed in tiny_client fixture: {resp.text}"
        token = resp.json()["access_token"]
        c.headers.update({"Authorization": f"Bearer {token}"})
        yield c

    # Restore to seeded DB for other tests
    # (the session fixture will have already set it back after tiny_db teardown)


# ===========================================================================
# 1. Dashboard
# ===========================================================================

class TestDashboard:
    def test_dashboard_200(self, client):
        r = client.get("/api/analytics/dashboard")
        assert r.status_code == 200

    def test_dashboard_top_level_keys(self, client):
        data = client.get("/api/analytics/dashboard").json()
        for key in [
            "total_projects", "total_risks", "critical_risks", "high_risk_projects",
            "mitigation_completion_rate", "overdue_mitigations",
            "overall_risk_exposure", "residual_risk_exposure",
            "severity_distribution", "category_distribution",
            "department_analysis", "project_comparisons", "risk_trends",
            "recent_activities", "critical_risk_alerts", "top_5_risks",
        ]:
            assert key in data, f"Missing key: {key}"

    def test_dashboard_counts_positive(self, client):
        data = client.get("/api/analytics/dashboard").json()
        assert data["total_projects"] == 40
        assert data["total_risks"] == 240
        assert data["overall_risk_exposure"] > 0

    def test_severity_distribution_all_bands(self, client):
        data = client.get("/api/analytics/dashboard").json()
        dist = data["severity_distribution"]
        for band in ["Low", "Medium", "High", "Critical"]:
            assert band in dist
        total = sum(dist.values())
        assert total == data["total_risks"]

    def test_category_distribution_all_8(self, client):
        data = client.get("/api/analytics/dashboard").json()
        dist = data["category_distribution"]
        for cat in [
            "Financial", "Technical", "Operational", "Resource",
            "Schedule", "Security", "Environmental", "Compliance",
        ]:
            assert cat in dist

    def test_top_5_risks_at_most_5(self, client):
        data = client.get("/api/analytics/dashboard").json()
        assert len(data["top_5_risks"]) <= 5

    def test_top_5_risks_have_required_fields(self, client):
        data = client.get("/api/analytics/dashboard").json()
        for item in data["top_5_risks"]:
            for f in ["risk_id", "title", "risk_score", "severity"]:
                assert f in item

    def test_department_analysis_non_empty(self, client):
        data = client.get("/api/analytics/dashboard").json()
        assert len(data["department_analysis"]) > 0

    def test_project_comparisons_has_all_projects(self, client):
        data = client.get("/api/analytics/dashboard").json()
        # Every project with risks should appear
        assert len(data["project_comparisons"]) > 0

    def test_no_nan_in_response(self, client):
        import json
        raw = client.get("/api/analytics/dashboard").content
        # JSON must not contain bare NaN or Infinity tokens
        assert b"NaN" not in raw
        assert b"Infinity" not in raw

    def test_dashboard_updates_after_adding_critical_risk(self, client, tmp_db):
        """KPIs must update immediately after a new Critical risk is inserted."""
        import app.db.database as _db_mod
        _db_mod.DB_PATH = tmp_db

        # Grab baseline
        before = client.get("/api/analytics/dashboard").json()
        before_critical = before["critical_risks"]
        before_exposure = before["overall_risk_exposure"]

        # Insert a Critical risk directly (probability=5, impact=5 → score=25, severity=Critical)
        conn = sqlite3.connect(str(tmp_db))
        conn.execute("PRAGMA foreign_keys = ON")
        # Pick the first project_id from the seeded data
        pid = conn.execute("SELECT project_id FROM projects LIMIT 1").fetchone()[0]
        conn.execute("""
            INSERT INTO risks
                (risk_id, project_id, title, category, probability, impact,
                 risk_score, severity, risk_owner, identification_date, status)
            VALUES
                ('RSK-TEST-CRIT', ?, 'Test Critical Risk', 'Security', 5, 5, 25, 'Critical',
                 'Tester', date('now'), 'Open')
        """, (pid,))
        conn.commit()
        conn.close()

        after = client.get("/api/analytics/dashboard").json()
        assert after["critical_risks"] == before_critical + 1
        assert after["overall_risk_exposure"] == before_exposure + 25
        assert after["total_risks"] == before["total_risks"] + 1

        # Cleanup: remove the test risk
        conn = sqlite3.connect(str(tmp_db))
        conn.execute("PRAGMA foreign_keys = ON")
        conn.execute("DELETE FROM risks WHERE risk_id = 'RSK-TEST-CRIT'")
        conn.commit()
        conn.close()


# ===========================================================================
# 2. Heatmap
# ===========================================================================

class TestHeatmap:
    def test_heatmap_200(self, client):
        r = client.get("/api/analytics/heatmap")
        assert r.status_code == 200

    def test_heatmap_has_25_cells(self, client):
        data = client.get("/api/analytics/heatmap").json()
        assert len(data["heatmap"]) == 25

    def test_heatmap_cell_structure(self, client):
        data = client.get("/api/analytics/heatmap").json()
        for cell in data["heatmap"]:
            assert "probability" in cell
            assert "impact" in cell
            assert "risk_score" in cell
            assert "severity" in cell
            assert "count" in cell
            assert "risks" in cell
            assert isinstance(cell["risks"], list)

    def test_heatmap_total_count_equals_total_risks(self, client):
        heatmap_data = client.get("/api/analytics/heatmap").json()
        dashboard_data = client.get("/api/analytics/dashboard").json()
        total_in_cells = sum(c["count"] for c in heatmap_data["heatmap"])
        assert total_in_cells == dashboard_data["total_risks"]

    def test_heatmap_cell_scores_correct(self, client):
        data = client.get("/api/analytics/heatmap").json()
        for cell in data["heatmap"]:
            expected_score = cell["probability"] * cell["impact"]
            assert cell["risk_score"] == expected_score

    def test_heatmap_updates_after_new_critical_risk(self, client, tmp_db):
        """Heatmap count at (5,5) should increase after inserting a p=5, i=5 risk."""
        import app.db.database as _db_mod
        _db_mod.DB_PATH = tmp_db

        def _cell_55_count():
            data = client.get("/api/analytics/heatmap").json()
            return next(
                c["count"] for c in data["heatmap"]
                if c["probability"] == 5 and c["impact"] == 5
            )

        before = _cell_55_count()

        conn = sqlite3.connect(str(tmp_db))
        conn.execute("PRAGMA foreign_keys = ON")
        pid = conn.execute("SELECT project_id FROM projects LIMIT 1").fetchone()[0]
        conn.execute("""
            INSERT INTO risks
                (risk_id, project_id, title, category, probability, impact,
                 risk_score, severity, risk_owner, identification_date, status)
            VALUES
                ('RSK-HMAP-55', ?, 'Heatmap Test', 'Security', 5, 5, 25, 'Critical',
                 'Tester', date('now'), 'Open')
        """, (pid,))
        conn.commit()
        conn.close()

        after = _cell_55_count()
        assert after == before + 1

        # Cleanup
        conn = sqlite3.connect(str(tmp_db))
        conn.execute("PRAGMA foreign_keys = ON")
        conn.execute("DELETE FROM risks WHERE risk_id = 'RSK-HMAP-55'")
        conn.commit()
        conn.close()


# ===========================================================================
# 3. Deep Analytics (overview)
# ===========================================================================

class TestOverview:
    def test_overview_200(self, client):
        r = client.get("/api/analytics/overview")
        assert r.status_code == 200

    def test_overview_top_level_keys(self, client):
        data = client.get("/api/analytics/overview").json()
        for key in [
            "risk_score_statistics", "budget_statistics",
            "new_vs_resolved_risks", "correlation_matrix",
            "residual_by_project", "residual_by_category",
        ]:
            assert key in data, f"Missing key: {key}"

    def test_risk_score_statistics_fields(self, client):
        data = client.get("/api/analytics/overview").json()
        stats = data["risk_score_statistics"]
        for f in ["count", "mean", "median", "std", "min", "max", "q25", "q75"]:
            assert f in stats, f"Missing stats field: {f}"
        assert stats["count"] == 240

    def test_budget_statistics_fields(self, client):
        data = client.get("/api/analytics/overview").json()
        stats = data["budget_statistics"]
        for f in ["count", "mean", "median", "min", "max"]:
            assert f in stats
        assert stats["count"] == 40

    def test_no_nan_in_overview(self, client):
        raw = client.get("/api/analytics/overview").content
        assert b"NaN" not in raw
        assert b"Infinity" not in raw

    def test_correlation_matrix_non_empty(self, client):
        data = client.get("/api/analytics/overview").json()
        corr = data["correlation_matrix"]
        assert len(corr) > 0
        # Diagonal entries must be 1.0
        for col in corr:
            assert abs(corr[col][col] - 1.0) < 1e-6, f"Diagonal for {col} is not 1.0"

    def test_new_vs_resolved_is_list(self, client):
        data = client.get("/api/analytics/overview").json()
        nvr = data["new_vs_resolved_risks"]
        assert isinstance(nvr, list)
        for item in nvr:
            assert "month" in item
            assert "new" in item
            assert "resolved" in item

    def test_residual_by_project_non_empty(self, client):
        data = client.get("/api/analytics/overview").json()
        assert len(data["residual_by_project"]) > 0

    def test_residual_by_category_non_empty(self, client):
        data = client.get("/api/analytics/overview").json()
        assert len(data["residual_by_category"]) > 0

    def test_residual_reduction_non_negative(self, client):
        data = client.get("/api/analytics/overview").json()
        # Residual score should be <= original (reduction >= 0)
        for item in data["residual_by_project"]:
            assert item["reduction"] >= -0.01  # allow tiny float rounding


# ===========================================================================
# 4. Mitigations summary
# ===========================================================================

class TestMitigationSummary:
    def test_mitigations_200(self, client):
        r = client.get("/api/analytics/mitigations")
        assert r.status_code == 200

    def test_mitigations_top_level_keys(self, client):
        data = client.get("/api/analytics/mitigations").json()
        for key in [
            "total_mitigations", "status_counts",
            "avg_effectiveness_score", "avg_residual_risk_score",
        ]:
            assert key in data

    def test_mitigations_total_matches_seed(self, client):
        data = client.get("/api/analytics/mitigations").json()
        assert data["total_mitigations"] == 130

    def test_status_counts_sum_to_total(self, client):
        data = client.get("/api/analytics/mitigations").json()
        total = data["total_mitigations"]
        counts_sum = sum(data["status_counts"].values())
        assert counts_sum == total

    def test_avg_effectiveness_range(self, client):
        data = client.get("/api/analytics/mitigations").json()
        avg_eff = data["avg_effectiveness_score"]
        if avg_eff is not None:
            assert 0.0 <= avg_eff <= 100.0

    def test_no_nan_in_response(self, client):
        raw = client.get("/api/analytics/mitigations").content
        assert b"NaN" not in raw
        assert b"Infinity" not in raw


# ===========================================================================
# 5. Smart Insights
# ===========================================================================

class TestSmartInsights:
    def test_insights_200(self, client):
        r = client.get("/api/analytics/insights")
        assert r.status_code == 200

    def test_insights_top_level_keys(self, client):
        data = client.get("/api/analytics/insights").json()
        assert "insights" in data
        assert "total_insights" in data

    def test_insights_is_list(self, client):
        data = client.get("/api/analytics/insights").json()
        assert isinstance(data["insights"], list)

    def test_insights_count_matches_total(self, client):
        data = client.get("/api/analytics/insights").json()
        assert data["total_insights"] == len(data["insights"])

    def test_insights_non_empty_on_seeded_data(self, client):
        data = client.get("/api/analytics/insights").json()
        assert data["total_insights"] > 0, "Expected at least one insight on seeded data"

    def test_insight_has_type_and_message(self, client):
        data = client.get("/api/analytics/insights").json()
        for insight in data["insights"]:
            assert "type" in insight
            assert "message" in insight
            assert isinstance(insight["message"], str)
            assert len(insight["message"]) > 0

    def test_insights_reflect_actual_db_records(self, client):
        """Insight messages must not be hardcoded — they should reference seeded data."""
        data = client.get("/api/analytics/insights").json()
        # At minimum, there should be a high_risk_project or common_category insight
        types = {i["type"] for i in data["insights"]}
        assert len(types & {"high_risk_project", "common_category", "elevated_department_risk"}) > 0

    def test_no_nan_in_response(self, client):
        raw = client.get("/api/analytics/insights").content
        assert b"NaN" not in raw
        assert b"Infinity" not in raw


# ===========================================================================
# 6. What-If Simulation
# ===========================================================================

class TestWhatIf:
    def _get_first_risk_id(self, client) -> str:
        data = client.get("/api/analytics/dashboard").json()
        return data["top_5_risks"][0]["risk_id"]

    def test_whatif_200_with_risk_id(self, client):
        risk_id = self._get_first_risk_id(client)
        r = client.post("/api/analytics/what-if", json={
            "risk_id": risk_id,
            "simulated_probability": 4,
            "simulated_impact": 4,
            "simulated_effectiveness": 50.0,
        })
        assert r.status_code == 200

    def test_whatif_response_structure(self, client):
        risk_id = self._get_first_risk_id(client)
        data = client.post("/api/analytics/what-if", json={
            "risk_id": risk_id,
            "simulated_probability": 3,
            "simulated_impact": 3,
            "simulated_effectiveness": 40.0,
        }).json()
        assert "original" in data
        assert "simulated" in data
        assert "portfolio" in data
        assert data["db_modified"] is False

    def test_whatif_original_scores_correct(self, client, tmp_db):
        """The 'original' block must match what is stored in the DB."""
        # Find a risk we know
        conn = sqlite3.connect(str(tmp_db))
        row = conn.execute(
            "SELECT risk_id, probability, impact, risk_score, severity FROM risks LIMIT 1"
        ).fetchone()
        conn.close()
        risk_id, prob, impact, stored_score, severity = row

        data = client.post("/api/analytics/what-if", json={
            "risk_id": risk_id,
            "simulated_probability": prob,
            "simulated_impact": impact,
            "simulated_effectiveness": 0.0,
        }).json()

        assert data["original"]["probability"] == prob
        assert data["original"]["impact"] == impact
        assert data["original"]["risk_score"] == stored_score
        assert data["original"]["severity"] == severity

    def test_whatif_simulated_scores_computed_correctly(self, client):
        """score = p * i, residual = score * (1 - eff/100)."""
        data = client.post("/api/analytics/what-if", json={
            "risk_id": None,
            "baseline_probability": 2,
            "baseline_impact": 3,
            "simulated_probability": 4,
            "simulated_impact": 5,
            "simulated_effectiveness": 50.0,
        }).json()
        assert data["simulated"]["risk_score"] == 20          # 4 * 5
        assert data["simulated"]["severity"] == "Critical"    # 20 → Critical (17-25)
        assert abs(data["simulated"]["residual_risk_score"] - 10.0) < 1e-6  # 20 * 0.5

    def test_whatif_does_not_modify_db(self, client, tmp_db):
        """After running what-if, the DB row must be unchanged."""
        conn = sqlite3.connect(str(tmp_db))
        row = conn.execute(
            "SELECT risk_id, probability, impact, risk_score FROM risks LIMIT 1"
        ).fetchone()
        conn.close()
        risk_id, prob, impact, score = row

        client.post("/api/analytics/what-if", json={
            "risk_id": risk_id,
            "simulated_probability": 1,
            "simulated_impact": 1,
            "simulated_effectiveness": 100.0,
        })

        conn = sqlite3.connect(str(tmp_db))
        after = conn.execute(
            "SELECT probability, impact, risk_score FROM risks WHERE risk_id = ?",
            (risk_id,),
        ).fetchone()
        conn.close()
        assert after[0] == prob
        assert after[1] == impact
        assert after[2] == score

    def test_whatif_404_on_unknown_risk(self, client):
        r = client.post("/api/analytics/what-if", json={
            "risk_id": "RSK-DOES-NOT-EXIST-99999",
            "simulated_probability": 3,
            "simulated_impact": 3,
            "simulated_effectiveness": 50.0,
        })
        assert r.status_code == 404

    def test_whatif_baseline_mode_no_risk_id(self, client):
        data = client.post("/api/analytics/what-if", json={
            "risk_id": None,
            "baseline_probability": 3,
            "baseline_impact": 3,
            "simulated_probability": 5,
            "simulated_impact": 5,
            "simulated_effectiveness": 25.0,
        }).json()
        assert data["simulated"]["risk_score"] == 25
        assert data["simulated"]["severity"] == "Critical"
        # residual = 25 * 0.75 = 18.75
        assert abs(data["simulated"]["residual_risk_score"] - 18.75) < 1e-6

    def test_whatif_no_nan_in_response(self, client):
        raw = client.post("/api/analytics/what-if", content=b'{"risk_id":null,"baseline_probability":2,"baseline_impact":2,"simulated_probability":3,"simulated_impact":3,"simulated_effectiveness":60.0}',
                          headers={"Content-Type": "application/json"}).content
        assert b"NaN" not in raw
        assert b"Infinity" not in raw


# ===========================================================================
# 7. Predictions (ML)
# ===========================================================================

class TestPredictions:
    def test_predictions_200(self, client):
        r = client.get("/api/analytics/predictions")
        assert r.status_code == 200

    def test_predictions_ml_available_on_seeded_data(self, client):
        """With 240 risks the model should train successfully."""
        data = client.get("/api/analytics/predictions").json()
        assert data["ml_available"] is True, (
            f"Expected ml_available=True but got explanation: "
            f"{data.get('explanation', '')}"
        )

    def test_predictions_top_level_keys(self, client):
        data = client.get("/api/analytics/predictions").json()
        for key in [
            "ml_available", "model_comparison", "feature_importances",
            "top_predicted_high_risk", "trend_analysis",
            "model_selection_rationale", "input_features_summary", "limitations",
        ]:
            assert key in data, f"Missing key: {key}"

    def test_predictions_model_comparison_keys(self, client):
        data = client.get("/api/analytics/predictions").json()
        mc = data["model_comparison"]
        for model in ["decision_tree", "random_forest"]:
            assert model in mc
            for field in ["accuracy", "weighted_f1", "train_size", "test_size"]:
                assert field in mc[model], f"Missing {field} in {model}"

    def test_predictions_model_comparison_best_model(self, client):
        data = client.get("/api/analytics/predictions").json()
        assert data["model_comparison"]["best_model"] in {"Decision Tree", "Random Forest"}

    def test_predictions_accuracy_in_range(self, client):
        data = client.get("/api/analytics/predictions").json()
        for model_key in ["decision_tree", "random_forest"]:
            acc = data["model_comparison"][model_key]["accuracy"]
            if acc is not None:
                assert 0.0 <= acc <= 1.0

    def test_predictions_feature_importances(self, client):
        data = client.get("/api/analytics/predictions").json()
        fi = data["feature_importances"]
        assert isinstance(fi, list)
        assert len(fi) > 0
        for item in fi:
            assert "feature" in item
            assert "importance" in item

    def test_predictions_top_predicted_risks(self, client):
        data = client.get("/api/analytics/predictions").json()
        top = data["top_predicted_high_risk"]
        assert isinstance(top, list)
        for item in top:
            assert "risk_id" in item
            assert "escalation_probability" in item
            prob = item["escalation_probability"]
            if prob is not None:
                assert 0.0 <= prob <= 1.0

    def test_predictions_trend_analysis(self, client):
        data = client.get("/api/analytics/predictions").json()
        trend = data["trend_analysis"]
        assert "direction" in trend
        assert trend["direction"] in {"increasing", "decreasing", "stable", "insufficient_data"}

    def test_predictions_limitations_non_empty(self, client):
        data = client.get("/api/analytics/predictions").json()
        assert isinstance(data["limitations"], list)
        assert len(data["limitations"]) > 0

    def test_predictions_input_features_excludes_probability_impact(self, client):
        """Non-leaky features: probability and impact must NOT be in features_used."""
        data = client.get("/api/analytics/predictions").json()
        features = data["input_features_summary"]["features_used"]
        assert "probability" not in features
        assert "impact" not in features

    def test_predictions_no_nan_in_response(self, client):
        raw = client.get("/api/analytics/predictions").content
        assert b"NaN" not in raw
        assert b"Infinity" not in raw

    def test_predictions_ml_available_false_on_tiny_db(self, tiny_db):
        """With only 5 risks, ml_available must be False."""
        import app.db.database as _db_mod
        _db_mod.DB_PATH = tiny_db

        from app.analytics.predictor import get_risk_predictions
        result = get_risk_predictions()
        assert result["ml_available"] is False
        assert "explanation" in result
        assert "5" in result["explanation"] or "30" in result["explanation"]
