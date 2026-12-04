"""
app/routes/analytics.py
-----------------------
Analytics API router for PRMAMS.

Exposes all analytics, insights, what-if simulation, and ML prediction
endpoints under the /api/analytics prefix.  All responses are JSON-safe
(NaN / Inf replaced before serialisation).
"""

from __future__ import annotations

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from app.analytics.engine import (
    get_dashboard_summary,
    get_deep_analytics,
    get_heatmap_data,
    get_mitigation_summary,
    get_smart_insights,
    run_what_if_simulation,
)
from app.analytics.predictor import get_risk_predictions

router = APIRouter(prefix="/api/analytics", tags=["analytics"])


# ---------------------------------------------------------------------------
# Request model for What-If simulation
# ---------------------------------------------------------------------------

class WhatIfRequest(BaseModel):
    """Body for POST /api/analytics/what-if."""

    risk_id: str | None = Field(
        default=None,
        description="Existing risk ID to use as baseline.  Omit if supplying baseline values.",
    )
    baseline_probability: int | None = Field(
        default=None,
        ge=1, le=5,
        description="Baseline probability (1-5) when risk_id is not provided.",
    )
    baseline_impact: int | None = Field(
        default=None,
        ge=1, le=5,
        description="Baseline impact (1-5) when risk_id is not provided.",
    )
    simulated_probability: int = Field(..., ge=1, le=5, description="Simulated probability (1-5).")
    simulated_impact: int = Field(..., ge=1, le=5, description="Simulated impact (1-5).")
    simulated_effectiveness: float = Field(
        ..., ge=0.0, le=100.0,
        description="Simulated mitigation effectiveness (0-100%).",
    )


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------

@router.get("/dashboard", summary="Dashboard KPI summary")
def dashboard():
    """Return all dashboard KPIs, distributions, project comparisons, and recent activity."""
    return get_dashboard_summary()


@router.get("/heatmap", summary="5×5 risk probability-impact heatmap")
def heatmap():
    """Return 25 heatmap cells (probability 1-5 × impact 1-5) with counts and risk lists."""
    return get_heatmap_data()


@router.get("/overview", summary="Deep analytics: stats, correlations, trends")
def overview():
    """Return descriptive statistics, new-vs-resolved trends, Pearson correlation matrix,
    and before-after residual risk comparisons by project and category."""
    return get_deep_analytics()


@router.get("/mitigations", summary="Mitigation summary and effectiveness metrics")
def mitigations():
    """Return mitigation status counts, average effectiveness, and residual reduction metrics."""
    return get_mitigation_summary()


@router.get("/insights", summary="Smart data-driven analytical insights")
def insights():
    """Return dynamically generated observations about highest-risk projects, common categories,
    elevated departments, risk trends, overdue mitigations, and ineffective strategies."""
    return get_smart_insights()


@router.post("/what-if", summary="What-If risk simulation (read-only)")
def what_if(body: WhatIfRequest):
    """Simulate a change in probability, impact, and mitigation effectiveness.

    Returns original vs simulated risk scores, severities, residual scores, and
    portfolio exposure delta.  The database is never modified.
    """
    result = run_what_if_simulation(
        risk_id=body.risk_id,
        simulated_probability=body.simulated_probability,
        simulated_impact=body.simulated_impact,
        simulated_effectiveness=body.simulated_effectiveness,
        baseline_probability=body.baseline_probability,
        baseline_impact=body.baseline_impact,
    )
    if "error" in result:
        raise HTTPException(status_code=404, detail=result["error"])
    return result


@router.get("/predictions", summary="ML risk escalation predictions")
def predictions():
    """Train and compare Decision Tree + Random Forest classifiers to predict which risks
    will escalate to High/Critical severity.  Returns model metrics, feature importances,
    top predicted high-risk items, trend analysis, and model limitations.

    Returns ml_available=False with an explanation when the dataset is too small (<30 risks)
    or only one severity class is present.
    """
    return get_risk_predictions()
