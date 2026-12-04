"""
tests/test_ai_analyzer.py
--------------------------
Tests for the AI Risk Analyzer endpoint.

Coverage:
  1. 401  — unauthenticated POST returns 401
  2. 200  — unset/placeholder credentials fall back to Smart Rule Engine
            (200 OK, provider_used="smart-rule-engine", valid 8-sector counts and scores)
  3. 422  — empty / missing fields return 422
  4. 200  — mocked watsonx.ai call returns correctly computed data
            (8 exact sector counts, server-computed P*I scores, severity bands,
             provider_used="watsonx.ai")
  5. 200  — mocked Gemini call returns correctly computed data
            (provider_used="gemini")
  6. 200  — static/js/ai_analyzer.js exists and is served

All IBM Cloud / watsonx.ai / Gemini HTTP calls are mocked via httpx.
Zero live network calls are made.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
from fastapi.testclient import TestClient

# ---------------------------------------------------------------------------
# Shared fixture — isolated DB + authenticated client (reuses auth pattern)
# ---------------------------------------------------------------------------

_ALL_SECTORS = [
    "Technical", "Financial", "Security", "Operational",
    "Human Resources", "Schedule", "Legal", "Environmental",
]


@pytest.fixture(scope="module")
def _tmp_db(tmp_path_factory):
    return tmp_path_factory.mktemp("ai_db") / "test_ai_analyzer.db"


@pytest.fixture(scope="module")
def raw_client(_tmp_db):
    """Unauthenticated TestClient backed by an isolated database."""
    import app.db.database as _db_mod
    _db_mod.DB_PATH = _tmp_db

    from app.db.schema import create_all_tables
    from app.db.seed_data import seed_database

    create_all_tables()
    seed_database(force=True)

    from app.main import app as fastapi_app
    with TestClient(fastapi_app, raise_server_exceptions=True) as c:
        yield c


@pytest.fixture(scope="module")
def auth_client(raw_client):
    """TestClient authenticated as the demo admin."""
    resp = raw_client.post(
        "/api/auth/login", json={"username": "admin", "password": "Admin@123"}
    )
    assert resp.status_code == 200
    token = resp.json()["access_token"]
    raw_client.headers.update({"Authorization": f"Bearer {token}"})
    yield raw_client
    raw_client.headers.pop("Authorization", None)


# ---------------------------------------------------------------------------
# Helper — build fake HTTP responses for mocking
# ---------------------------------------------------------------------------

def _fake_watsonx_response(risks: list) -> MagicMock:
    """Return a mock httpx.Response carrying a valid watsonx.ai JSON payload."""
    payload = {
        "summary": "This project carries multiple risks across diverse sectors.",
        "risks":   risks,
    }
    mock_resp = MagicMock()
    mock_resp.status_code = 200
    mock_resp.json.return_value = {
        "choices": [
            {"message": {"content": json.dumps(payload)}}
        ]
    }
    return mock_resp


def _fake_gemini_response(risks: list) -> MagicMock:
    """Return a mock httpx.Response carrying a valid Gemini JSON payload."""
    payload = {
        "summary": "This project carries multiple risks across diverse sectors.",
        "risks":   risks,
    }
    mock_resp = MagicMock()
    mock_resp.status_code = 200
    mock_resp.json.return_value = {
        "candidates": [
            {"content": {"parts": [{"text": json.dumps(payload)}]}}
        ]
    }
    return mock_resp


def _fake_iam_response() -> MagicMock:
    """Return a mock IAM token response."""
    mock = MagicMock()
    mock.status_code = 200
    mock.json.return_value = {"access_token": "fake-iam-token", "expires_in": 3600}
    return mock


# ---------------------------------------------------------------------------
# 1. Unauthenticated — 401
# ---------------------------------------------------------------------------

class TestUnauthenticated:
    def test_no_token_returns_401(self, raw_client):
        raw_client.headers.pop("Authorization", None)
        resp = raw_client.post(
            "/api/ai-risk-analyzer",
            json={"project_name": "X", "project_description": "Y"},
        )
        assert resp.status_code == 401, (
            f"Expected 401 without auth, got {resp.status_code}: {resp.text}"
        )


# ---------------------------------------------------------------------------
# 2. Smart Rule Engine fallback — no credentials → 200, provider_used=smart-rule-engine
# ---------------------------------------------------------------------------

class TestSmartRuleEngineFallback:
    """When both WATSONX and GEMINI keys are unset/placeholder, the built-in
    Smart Rule Engine must respond with 200 and valid structured data."""

    def _run(self, auth_client, project_name="Generic Software Project",
             project_description="A standard software development project."):
        import app.routes.ai_analyzer as mod

        orig_wx_key  = mod.WATSONX_API_KEY
        orig_wx_pid  = mod.WATSONX_PROJECT_ID
        orig_gem_key = mod.GEMINI_API_KEY
        try:
            mod.WATSONX_API_KEY    = ""
            mod.WATSONX_PROJECT_ID = ""
            mod.GEMINI_API_KEY     = ""
            resp = auth_client.post(
                "/api/ai-risk-analyzer",
                json={
                    "project_name":        project_name,
                    "project_description": project_description,
                },
            )
            return resp
        finally:
            mod.WATSONX_API_KEY    = orig_wx_key
            mod.WATSONX_PROJECT_ID = orig_wx_pid
            mod.GEMINI_API_KEY     = orig_gem_key

    def test_returns_200(self, auth_client):
        resp = self._run(auth_client)
        assert resp.status_code == 200, (
            f"Expected 200 from Smart Rule Engine, got {resp.status_code}: {resp.text}"
        )

    def test_provider_used_is_smart_rule_engine(self, auth_client):
        data = self._run(auth_client).json()
        assert data.get("provider_used") == "smart-rule-engine", (
            f"Expected provider_used='smart-rule-engine', got {data.get('provider_used')!r}"
        )

    def test_placeholder_key_still_uses_rule_engine(self, auth_client):
        """Placeholder strings must be treated the same as empty keys."""
        import app.routes.ai_analyzer as mod

        orig_wx_key  = mod.WATSONX_API_KEY
        orig_wx_pid  = mod.WATSONX_PROJECT_ID
        orig_gem_key = mod.GEMINI_API_KEY
        try:
            mod.WATSONX_API_KEY    = "your_copied_api_key_here"
            mod.WATSONX_PROJECT_ID = "your_copied_project_id_here"
            mod.GEMINI_API_KEY     = ""
            resp = auth_client.post(
                "/api/ai-risk-analyzer",
                json={
                    "project_name":        "Placeholder Key Test",
                    "project_description": "Testing that placeholder keys trigger the rule engine.",
                },
            )
            assert resp.status_code == 200
            assert resp.json().get("provider_used") == "smart-rule-engine"
        finally:
            mod.WATSONX_API_KEY    = orig_wx_key
            mod.WATSONX_PROJECT_ID = orig_wx_pid
            mod.GEMINI_API_KEY     = orig_gem_key

    def test_all_8_sectors_in_sector_counts(self, auth_client):
        counts = self._run(auth_client).json()["sector_counts"]
        assert set(counts.keys()) == set(_ALL_SECTORS), (
            f"sector_counts keys mismatch: {set(counts.keys())}"
        )

    def test_zero_count_sectors_included(self, auth_client):
        counts = self._run(auth_client).json()["sector_counts"]
        for sector in _ALL_SECTORS:
            assert sector in counts, f"Sector '{sector}' missing from sector_counts"

    def test_total_risks_at_least_7(self, auth_client):
        """Base catalogue alone must produce at least 7 risks."""
        data = self._run(auth_client).json()
        assert data["total_risks"] >= 7, (
            f"Expected at least 7 risks, got {data['total_risks']}"
        )

    def test_server_computed_scores(self, auth_client):
        """Every risk's risk_score must equal probability * impact."""
        risks = self._run(auth_client).json()["risks"]
        for r in risks:
            expected_score = r["probability"] * r["impact"]
            assert r["risk_score"] == expected_score, (
                f"Risk {r['id']}: expected score {expected_score}, got {r['risk_score']}"
            )

    def test_all_severity_buckets_present(self, auth_client):
        counts = self._run(auth_client).json()["severity_counts"]
        for sev in ("Critical", "High", "Medium", "Low"):
            assert sev in counts, f"severity_counts missing key '{sev}'"

    def test_risk_fields_present(self, auth_client):
        """Every risk must carry all required fields."""
        risks = self._run(auth_client).json()["risks"]
        required = {
            "id", "title", "sector", "description", "why_it_occurs",
            "consequences", "probability", "impact", "risk_score", "severity",
            "preventive_measures", "mitigation_strategies",
        }
        for r in risks:
            missing = required - set(r.keys())
            assert not missing, f"Risk {r.get('id')} missing fields: {missing}"

    def test_domain_cloud_adds_extra_risks(self, auth_client):
        """Cloud/migration keywords should trigger additional domain-specific risks."""
        data_generic = self._run(auth_client).json()
        data_cloud   = self._run(
            auth_client,
            project_name="AWS Cloud Migration",
            project_description="Migrating all services to AWS using Kubernetes and Docker.",
        ).json()
        assert data_cloud["total_risks"] > data_generic["total_risks"], (
            "Cloud keywords should add extra risks beyond the base catalogue"
        )

    def test_summary_mentions_project_name(self, auth_client):
        data = self._run(
            auth_client,
            project_name="Unique Project Name XYZ",
            project_description="Some description.",
        ).json()
        assert "Unique Project Name XYZ" in data["summary"]

    def test_total_exposure_matches_sum_of_scores(self, auth_client):
        data = self._run(auth_client).json()
        expected = sum(r["risk_score"] for r in data["risks"])
        assert data["total_exposure"] == expected


# ---------------------------------------------------------------------------
# 3. Validation — 422 on empty/missing fields
# ---------------------------------------------------------------------------

class TestValidation:
    def test_empty_project_name_returns_422(self, auth_client):
        resp = auth_client.post(
            "/api/ai-risk-analyzer",
            json={"project_name": "   ", "project_description": "Valid desc"},
        )
        assert resp.status_code == 422

    def test_empty_description_returns_422(self, auth_client):
        resp = auth_client.post(
            "/api/ai-risk-analyzer",
            json={"project_name": "Valid name", "project_description": ""},
        )
        assert resp.status_code == 422

    def test_missing_fields_returns_422(self, auth_client):
        resp = auth_client.post("/api/ai-risk-analyzer", json={})
        assert resp.status_code == 422


# ---------------------------------------------------------------------------
# 4. Successful watsonx.ai analysis — 200 with correct computed values
# ---------------------------------------------------------------------------

# 10 risks covering all 8 sectors, with known P and I values
_SAMPLE_RISKS = [
    {"id": "AI-001", "title": "API versioning conflicts",        "sector": "Technical",        "description": "d", "why_it_occurs": "w", "consequences": "c", "probability": 4, "impact": 5, "preventive_measures": ["p1"], "mitigation_strategies": ["m1"]},
    {"id": "AI-002", "title": "Budget overrun",                  "sector": "Financial",        "description": "d", "why_it_occurs": "w", "consequences": "c", "probability": 3, "impact": 4, "preventive_measures": [],     "mitigation_strategies": []},
    {"id": "AI-003", "title": "Data breach via API",             "sector": "Security",         "description": "d", "why_it_occurs": "w", "consequences": "c", "probability": 2, "impact": 5, "preventive_measures": ["p1"], "mitigation_strategies": ["m1"]},
    {"id": "AI-004", "title": "Process bottleneck",              "sector": "Operational",      "description": "d", "why_it_occurs": "w", "consequences": "c", "probability": 3, "impact": 3, "preventive_measures": [],     "mitigation_strategies": []},
    {"id": "AI-005", "title": "Key staff departure",             "sector": "Human Resources",  "description": "d", "why_it_occurs": "w", "consequences": "c", "probability": 2, "impact": 4, "preventive_measures": ["p1"], "mitigation_strategies": []},
    {"id": "AI-006", "title": "Milestone slip",                  "sector": "Schedule",         "description": "d", "why_it_occurs": "w", "consequences": "c", "probability": 4, "impact": 3, "preventive_measures": [],     "mitigation_strategies": ["m1"]},
    {"id": "AI-007", "title": "Regulatory non-compliance",       "sector": "Legal",            "description": "d", "why_it_occurs": "w", "consequences": "c", "probability": 1, "impact": 5, "preventive_measures": ["p1"], "mitigation_strategies": ["m1"]},
    {"id": "AI-008", "title": "Carbon footprint overage",        "sector": "Environmental",    "description": "d", "why_it_occurs": "w", "consequences": "c", "probability": 1, "impact": 2, "preventive_measures": [],     "mitigation_strategies": []},
    {"id": "AI-009", "title": "Database performance degradation","sector": "Technical",        "description": "d", "why_it_occurs": "w", "consequences": "c", "probability": 3, "impact": 3, "preventive_measures": ["p1"], "mitigation_strategies": []},
    {"id": "AI-010", "title": "Vendor lock-in cost escalation",  "sector": "Financial",        "description": "d", "why_it_occurs": "w", "consequences": "c", "probability": 2, "impact": 3, "preventive_measures": [],     "mitigation_strategies": ["m1"]},
]

# Expected server-computed values for each risk (probability * impact → severity)
_EXPECTED_SCORES = {
    "AI-001": {"score": 20, "severity": "Critical"},  # 4*5=20
    "AI-002": {"score": 12, "severity": "High"},      # 3*4=12
    "AI-003": {"score": 10, "severity": "High"},      # 2*5=10
    "AI-004": {"score": 9,  "severity": "Medium"},    # 3*3=9
    "AI-005": {"score": 8,  "severity": "Medium"},    # 2*4=8
    "AI-006": {"score": 12, "severity": "High"},      # 4*3=12
    "AI-007": {"score": 5,  "severity": "Medium"},    # 1*5=5
    "AI-008": {"score": 2,  "severity": "Low"},       # 1*2=2
    "AI-009": {"score": 9,  "severity": "Medium"},    # 3*3=9
    "AI-010": {"score": 6,  "severity": "Medium"},    # 2*3=6
}

# Expected total_exposure = sum of all scores
_EXPECTED_EXPOSURE = sum(v["score"] for v in _EXPECTED_SCORES.values())  # 93

# Expected sector counts
_EXPECTED_SECTOR_COUNTS = {
    "Technical":       2,
    "Financial":       2,
    "Security":        1,
    "Operational":     1,
    "Human Resources": 1,
    "Schedule":        1,
    "Legal":           1,
    "Environmental":   1,
}

# Expected severity counts
_EXPECTED_SEVERITY_COUNTS = {
    "Critical": 1,
    "High":     3,
    "Medium":   5,
    "Low":      1,
}


class TestSuccessfulAnalysis:
    """Full mock of httpx.post — zero live network calls."""

    def _run(self, auth_client):
        import app.routes.ai_analyzer as mod

        orig_key     = mod.WATSONX_API_KEY
        orig_pid     = mod.WATSONX_PROJECT_ID
        orig_gem_key = mod.GEMINI_API_KEY

        # Seed credentials so watsonx.ai path is selected
        mod.WATSONX_API_KEY    = "test-api-key"
        mod.WATSONX_PROJECT_ID = "test-project-id"
        mod.GEMINI_API_KEY     = ""
        # Clear cached IAM token so our mock IAM call fires
        mod._iam_cache["token"]      = None
        mod._iam_cache["expires_at"] = 0.0

        call_count = {"n": 0}

        def _mock_post(url, **kwargs):
            call_count["n"] += 1
            if "iam.cloud.ibm.com" in url:
                return _fake_iam_response()
            return _fake_watsonx_response(_SAMPLE_RISKS)

        try:
            with patch("httpx.post", side_effect=_mock_post):
                resp = auth_client.post(
                    "/api/ai-risk-analyzer",
                    json={
                        "project_name":        "Healthcare Portal Modernisation",
                        "project_description": "Full rewrite of legacy patient portal to React + FastAPI.",
                    },
                )
            return resp
        finally:
            mod.WATSONX_API_KEY    = orig_key
            mod.WATSONX_PROJECT_ID = orig_pid
            mod.GEMINI_API_KEY     = orig_gem_key

    def test_returns_200(self, auth_client):
        resp = self._run(auth_client)
        assert resp.status_code == 200, f"Expected 200, got {resp.status_code}: {resp.text}"

    def test_provider_used_is_watsonx(self, auth_client):
        data = self._run(auth_client).json()
        assert data.get("provider_used") == "watsonx.ai", (
            f"Expected provider_used='watsonx.ai', got {data.get('provider_used')!r}"
        )

    def test_total_risks_count(self, auth_client):
        data = self._run(auth_client).json()
        assert data["total_risks"] == len(_SAMPLE_RISKS)

    def test_all_8_sectors_present_in_sector_counts(self, auth_client):
        counts = self._run(auth_client).json()["sector_counts"]
        assert set(counts.keys()) == set(_ALL_SECTORS), (
            f"sector_counts keys mismatch: {set(counts.keys())}"
        )

    def test_exact_sector_counts(self, auth_client):
        counts = self._run(auth_client).json()["sector_counts"]
        for sector, expected in _EXPECTED_SECTOR_COUNTS.items():
            assert counts[sector] == expected, (
                f"Sector '{sector}': expected {expected}, got {counts[sector]}"
            )

    def test_zero_count_sectors_included(self, auth_client):
        """All 8 sectors must appear even when count is 0 (none in this payload have 0,
        but guard against sectors disappearing from the response)."""
        counts = self._run(auth_client).json()["sector_counts"]
        for sector in _ALL_SECTORS:
            assert sector in counts, f"Sector '{sector}' missing from sector_counts"

    def test_server_computed_risk_scores(self, auth_client):
        """risk_score must equal probability * impact (server-side, not from AI JSON)."""
        risks = self._run(auth_client).json()["risks"]
        risk_map = {r["id"]: r for r in risks}
        for rid, expected in _EXPECTED_SCORES.items():
            r = risk_map.get(rid)
            assert r is not None, f"Risk {rid} missing from response"
            assert r["risk_score"] == expected["score"], (
                f"Risk {rid}: expected score {expected['score']}, got {r['risk_score']}"
            )

    def test_server_computed_severity(self, auth_client):
        """severity must come from compute_severity(compute_risk_score(P,I))."""
        risks = self._run(auth_client).json()["risks"]
        risk_map = {r["id"]: r for r in risks}
        for rid, expected in _EXPECTED_SCORES.items():
            r = risk_map.get(rid)
            assert r is not None, f"Risk {rid} missing"
            assert r["severity"] == expected["severity"], (
                f"Risk {rid}: expected severity '{expected['severity']}', got '{r['severity']}'"
            )

    def test_exact_severity_counts(self, auth_client):
        counts = self._run(auth_client).json()["severity_counts"]
        for sev, expected in _EXPECTED_SEVERITY_COUNTS.items():
            assert counts[sev] == expected, (
                f"Severity '{sev}': expected {expected}, got {counts[sev]}"
            )

    def test_total_exposure(self, auth_client):
        data = self._run(auth_client).json()
        assert data["total_exposure"] == _EXPECTED_EXPOSURE, (
            f"Expected total_exposure={_EXPECTED_EXPOSURE}, got {data['total_exposure']}"
        )

    def test_summary_present(self, auth_client):
        data = self._run(auth_client).json()
        assert isinstance(data["summary"], str)
        assert len(data["summary"]) > 0

    def test_risk_fields_present(self, auth_client):
        """Every risk must carry all required fields."""
        risks = self._run(auth_client).json()["risks"]
        required = {
            "id", "title", "sector", "description", "why_it_occurs",
            "consequences", "probability", "impact", "risk_score", "severity",
            "preventive_measures", "mitigation_strategies",
        }
        for r in risks:
            missing = required - set(r.keys())
            assert not missing, f"Risk {r.get('id')} missing fields: {missing}"

    def test_iam_token_is_cached(self, auth_client):
        """Second call should reuse cached IAM token (only 1 IAM call, 2 wx calls)."""
        import app.routes.ai_analyzer as mod

        orig_key     = mod.WATSONX_API_KEY
        orig_pid     = mod.WATSONX_PROJECT_ID
        orig_gem_key = mod.GEMINI_API_KEY
        mod.WATSONX_API_KEY    = "test-api-key"
        mod.WATSONX_PROJECT_ID = "test-project-id"
        mod.GEMINI_API_KEY     = ""

        # Seed a valid cached token (not yet expired)
        import time
        mod._iam_cache["token"]      = "pre-cached-token"
        mod._iam_cache["expires_at"] = time.time() + 3600

        iam_calls = {"n": 0}

        def _mock_post(url, **kwargs):
            if "iam.cloud.ibm.com" in url:
                iam_calls["n"] += 1
                return _fake_iam_response()
            return _fake_watsonx_response(_SAMPLE_RISKS)

        try:
            with patch("httpx.post", side_effect=_mock_post):
                auth_client.post(
                    "/api/ai-risk-analyzer",
                    json={
                        "project_name":        "Cache Test Project",
                        "project_description": "Testing IAM token caching behaviour.",
                    },
                )
            assert iam_calls["n"] == 0, (
                "IAM token should have been served from cache — no live call expected"
            )
        finally:
            mod.WATSONX_API_KEY    = orig_key
            mod.WATSONX_PROJECT_ID = orig_pid
            mod.GEMINI_API_KEY     = orig_gem_key
            mod._iam_cache["token"]      = None
            mod._iam_cache["expires_at"] = 0.0


# ---------------------------------------------------------------------------
# 5. Successful Gemini analysis — 200 with provider_used="gemini"
# ---------------------------------------------------------------------------

class TestGeminiAnalysis:
    """Mock httpx.post for Gemini path — zero live network calls."""

    def _run(self, auth_client):
        import app.routes.ai_analyzer as mod

        orig_wx_key  = mod.WATSONX_API_KEY
        orig_wx_pid  = mod.WATSONX_PROJECT_ID
        orig_gem_key = mod.GEMINI_API_KEY

        # Unset watsonx keys so Gemini path is selected
        mod.WATSONX_API_KEY    = ""
        mod.WATSONX_PROJECT_ID = ""
        mod.GEMINI_API_KEY     = "test-gemini-api-key"

        def _mock_post(url, **kwargs):
            # Gemini URL contains "generativelanguage.googleapis.com"
            if "generativelanguage" in url:
                return _fake_gemini_response(_SAMPLE_RISKS)
            # Should not reach IAM or watsonx
            raise AssertionError(f"Unexpected URL in Gemini test: {url}")

        try:
            with patch("httpx.post", side_effect=_mock_post):
                resp = auth_client.post(
                    "/api/ai-risk-analyzer",
                    json={
                        "project_name":        "Gemini Test Project",
                        "project_description": "Testing the Gemini provider path.",
                    },
                )
            return resp
        finally:
            mod.WATSONX_API_KEY    = orig_wx_key
            mod.WATSONX_PROJECT_ID = orig_wx_pid
            mod.GEMINI_API_KEY     = orig_gem_key

    def test_returns_200(self, auth_client):
        resp = self._run(auth_client)
        assert resp.status_code == 200, f"Expected 200 from Gemini, got {resp.status_code}: {resp.text}"

    def test_provider_used_is_gemini(self, auth_client):
        data = self._run(auth_client).json()
        assert data.get("provider_used") == "gemini", (
            f"Expected provider_used='gemini', got {data.get('provider_used')!r}"
        )

    def test_total_risks_count(self, auth_client):
        data = self._run(auth_client).json()
        assert data["total_risks"] == len(_SAMPLE_RISKS)

    def test_all_8_sectors_present(self, auth_client):
        counts = self._run(auth_client).json()["sector_counts"]
        assert set(counts.keys()) == set(_ALL_SECTORS)

    def test_server_computed_risk_scores(self, auth_client):
        """Gemini path must also use server-side P*I score computation."""
        risks = self._run(auth_client).json()["risks"]
        risk_map = {r["id"]: r for r in risks}
        for rid, expected in _EXPECTED_SCORES.items():
            r = risk_map.get(rid)
            assert r is not None, f"Risk {rid} missing from Gemini response"
            assert r["risk_score"] == expected["score"], (
                f"Risk {rid}: expected score {expected['score']}, got {r['risk_score']}"
            )

    def test_total_exposure(self, auth_client):
        data = self._run(auth_client).json()
        assert data["total_exposure"] == _EXPECTED_EXPOSURE

    def test_risk_fields_present(self, auth_client):
        risks = self._run(auth_client).json()["risks"]
        required = {
            "id", "title", "sector", "description", "why_it_occurs",
            "consequences", "probability", "impact", "risk_score", "severity",
            "preventive_measures", "mitigation_strategies",
        }
        for r in risks:
            missing = required - set(r.keys())
            assert not missing, f"Risk {r.get('id')} missing fields: {missing}"


# ---------------------------------------------------------------------------
# 6. Static file — ai_analyzer.js is served
# ---------------------------------------------------------------------------

class TestStaticFile:
    def test_ai_analyzer_js_served(self, raw_client):
        """GET /static/js/ai_analyzer.js must return 200 with JS content."""
        raw_client.headers.pop("Authorization", None)
        resp = raw_client.get("/static/js/ai_analyzer.js")
        assert resp.status_code == 200, (
            f"Expected 200 for ai_analyzer.js, got {resp.status_code}"
        )
        # Must be a JS file
        content_type = resp.headers.get("content-type", "")
        assert "javascript" in content_type or "text" in content_type, (
            f"Unexpected content-type: {content_type}"
        )
        # Must export renderAiAnalyzer
        assert "renderAiAnalyzer" in resp.text
