"""
app/analytics/engine.py
-----------------------
Analytics Engine for PRMAMS.

Reads live SQLite data via the shared connection factory and computes all
dashboard KPIs, heatmap data, deep analytics, mitigation summaries, smart
insights, and what-if simulations using Pandas and NumPy.

All returned dicts are JSON-safe (no NaN / Inf values).
"""

from __future__ import annotations

import math
from datetime import date, datetime
from typing import Any

import numpy as np
import pandas as pd

from app.db.database import get_connection, compute_risk_score, compute_severity

# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------

def _clean(value: Any) -> Any:
    """Replace NaN / Inf floats with None for safe JSON serialisation."""
    if isinstance(value, float):
        if math.isnan(value) or math.isinf(value):
            return None
    return value


def _clean_dict(d: dict) -> dict:
    """Recursively clean a dict of NaN / Inf values."""
    return {k: _clean_value(v) for k, v in d.items()}


def _clean_value(v: Any) -> Any:
    if isinstance(v, dict):
        return _clean_dict(v)
    if isinstance(v, list):
        return [_clean_value(i) for i in v]
    return _clean(v)


def _load_dataframes(conn) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """Load all four core tables into DataFrames from the given connection."""
    projects = pd.read_sql_query("SELECT * FROM projects", conn)
    risks = pd.read_sql_query("SELECT * FROM risks", conn)
    mitigations = pd.read_sql_query("SELECT * FROM mitigations", conn)
    history = pd.read_sql_query("SELECT * FROM risk_history ORDER BY recorded_date", conn)
    return projects, risks, mitigations, history


def _today() -> date:
    return date.today()


# ---------------------------------------------------------------------------
# Dashboard Summary
# ---------------------------------------------------------------------------

def get_dashboard_summary(conn=None) -> dict:
    """Compute all dashboard KPIs from live SQLite data.

    Returns a JSON-safe dict with 17 KPI fields plus nested distributions
    and project/risk detail lists.
    """
    _own = conn is None
    if _own:
        conn = get_connection()
    try:
        projects, risks, mitigations, history = _load_dataframes(conn)
    finally:
        if _own:
            conn.close()

    today = _today()

    total_projects = len(projects)
    total_risks = len(risks)

    # Critical risks
    critical_risks = int((risks["severity"] == "Critical").sum()) if total_risks else 0

    # High-risk projects: at least 1 Critical risk OR average risk_score >= 10
    if total_risks and total_projects:
        critical_proj_ids = set(risks.loc[risks["severity"] == "Critical", "project_id"].unique())
        avg_scores = risks.groupby("project_id")["risk_score"].mean()
        high_avg_proj_ids = set(avg_scores[avg_scores >= 10].index)
        high_risk_proj_ids = critical_proj_ids | high_avg_proj_ids
        high_risk_projects = int(projects["project_id"].isin(high_risk_proj_ids).sum())
    else:
        high_risk_projects = 0

    # Mitigation completion rate
    total_mit = len(mitigations)
    if total_mit:
        completed_mit = int((mitigations["status"] == "Completed").sum())
        mitigation_completion_rate = round(completed_mit / total_mit * 100, 1)
    else:
        mitigation_completion_rate = 0.0

    # Overdue mitigations
    if total_mit:
        overdue_mitigations = int((mitigations["status"] == "Overdue").sum())
        # Also count non-completed past deadline
        if "deadline" in mitigations.columns:
            mitigations["deadline_dt"] = pd.to_datetime(
                mitigations["deadline"], errors="coerce"
            ).dt.date
            past_due = mitigations[
                (mitigations["status"] != "Completed")
                & (mitigations["deadline_dt"] < today)
            ]
            overdue_mitigations = max(overdue_mitigations, len(past_due))
    else:
        overdue_mitigations = 0

    # Overall risk exposure: sum of all risk_scores
    overall_risk_exposure = float(risks["risk_score"].sum()) if total_risks else 0.0

    # Residual risk exposure: sum of residual_risk_score from mitigations (linked risks)
    residual_risk_exposure = float(mitigations["residual_risk_score"].sum()) if total_mit else 0.0

    # Severity distribution
    severity_order = ["Low", "Medium", "High", "Critical"]
    if total_risks:
        sev_counts = risks["severity"].value_counts().to_dict()
    else:
        sev_counts = {}
    severity_distribution = {s: int(sev_counts.get(s, 0)) for s in severity_order}

    # Category distribution
    categories = [
        "Financial", "Technical", "Operational", "Resource",
        "Schedule", "Security", "Environmental", "Compliance",
    ]
    if total_risks:
        cat_counts = risks["category"].value_counts().to_dict()
    else:
        cat_counts = {}
    category_distribution = {c: int(cat_counts.get(c, 0)) for c in categories}

    # Department analysis
    if total_risks and total_projects:
        merged = risks.merge(
            projects[["project_id", "department"]], on="project_id", how="left"
        )
        dept_grp = merged.groupby("department").agg(
            risk_count=("risk_id", "count"),
            avg_score=("risk_score", "mean"),
            critical_count=("severity", lambda x: (x == "Critical").sum()),
        ).reset_index()
        department_analysis = [
            _clean_dict({
                "department": row["department"],
                "risk_count": int(row["risk_count"]),
                "avg_risk_score": round(float(row["avg_score"]), 2),
                "critical_count": int(row["critical_count"]),
            })
            for _, row in dept_grp.iterrows()
        ]
    else:
        department_analysis = []

    # Project comparisons
    if total_risks and total_projects:
        proj_grp = risks.groupby("project_id").agg(
            risk_count=("risk_id", "count"),
            avg_score=("risk_score", "mean"),
            max_score=("risk_score", "max"),
            critical_count=("severity", lambda x: (x == "Critical").sum()),
        ).reset_index()
        proj_grp = proj_grp.merge(
            projects[["project_id", "project_name", "status", "priority", "department"]],
            on="project_id", how="left",
        )
        project_comparisons = [
            _clean_dict({
                "project_id": row["project_id"],
                "project_name": row["project_name"],
                "status": row["status"],
                "priority": row["priority"],
                "department": row["department"],
                "risk_count": int(row["risk_count"]),
                "avg_risk_score": round(float(row["avg_score"]), 2),
                "max_risk_score": int(row["max_score"]),
                "critical_count": int(row["critical_count"]),
            })
            for _, row in proj_grp.iterrows()
        ]
    else:
        project_comparisons = []

    # Risk trends from risk_history
    if len(history):
        history["recorded_date"] = pd.to_datetime(history["recorded_date"], errors="coerce")
        trend_grp = history.groupby(
            history["recorded_date"].dt.strftime("%Y-%m")
        ).agg(
            avg_score=("risk_score", "mean"),
            count=("risk_id", "count"),
        ).reset_index()
        trend_grp.columns = ["month", "avg_score", "count"]
        risk_trends = [
            _clean_dict({
                "month": row["month"],
                "avg_risk_score": round(float(row["avg_score"]), 2),
                "risk_count": int(row["count"]),
            })
            for _, row in trend_grp.iterrows()
        ]
    else:
        risk_trends = []

    # Recent activities: last 10 risks by created_at
    if total_risks:
        risks_sorted = risks.copy()
        if "created_at" in risks_sorted.columns:
            risks_sorted["created_at"] = pd.to_datetime(
                risks_sorted["created_at"], errors="coerce"
            )
            risks_sorted = risks_sorted.sort_values("created_at", ascending=False)
        recent_activities = [
            _clean_dict({
                "risk_id": row["risk_id"],
                "title": row["title"],
                "project_id": row["project_id"],
                "severity": row["severity"],
                "status": row["status"],
                "created_at": str(row.get("created_at", "")),
            })
            for _, row in risks_sorted.head(10).iterrows()
        ]
    else:
        recent_activities = []

    # Critical risk alerts
    if total_risks:
        critical_df = risks[risks["severity"] == "Critical"]
        critical_risk_alerts = [
            _clean_dict({
                "risk_id": row["risk_id"],
                "title": row["title"],
                "project_id": row["project_id"],
                "risk_score": int(row["risk_score"]),
                "status": row["status"],
            })
            for _, row in critical_df.iterrows()
        ]
    else:
        critical_risk_alerts = []

    # Top 5 risks by risk_score
    if total_risks:
        top5 = risks.nlargest(5, "risk_score")
        top_5_risks = [
            _clean_dict({
                "risk_id": row["risk_id"],
                "title": row["title"],
                "project_id": row["project_id"],
                "risk_score": int(row["risk_score"]),
                "severity": row["severity"],
                "category": row["category"],
                "status": row["status"],
            })
            for _, row in top5.iterrows()
        ]
    else:
        top_5_risks = []

    return {
        "total_projects": total_projects,
        "total_risks": total_risks,
        "critical_risks": critical_risks,
        "high_risk_projects": high_risk_projects,
        "mitigation_completion_rate": mitigation_completion_rate,
        "overdue_mitigations": overdue_mitigations,
        "overall_risk_exposure": overall_risk_exposure,
        "residual_risk_exposure": residual_risk_exposure,
        "severity_distribution": severity_distribution,
        "category_distribution": category_distribution,
        "department_analysis": department_analysis,
        "project_comparisons": project_comparisons,
        "risk_trends": risk_trends,
        "recent_activities": recent_activities,
        "critical_risk_alerts": critical_risk_alerts,
        "top_5_risks": top_5_risks,
    }


# ---------------------------------------------------------------------------
# 5x5 Heatmap
# ---------------------------------------------------------------------------

def get_heatmap_data(conn=None) -> dict:
    """Build a 5×5 probability-impact heatmap from live risks.

    Returns 25 cells keyed by (probability, impact) with count, risk_score,
    severity, and the list of risks that fall in that cell.
    """
    _own = conn is None
    if _own:
        conn = get_connection()
    try:
        risks = pd.read_sql_query(
            "SELECT risk_id, title, project_id, probability, impact, risk_score, severity, status FROM risks",
            conn,
        )
    finally:
        if _own:
            conn.close()

    cells: list[dict] = []
    for prob in range(1, 6):
        for imp in range(1, 6):
            score = compute_risk_score(prob, imp)
            sev = compute_severity(score)
            subset = risks[
                (risks["probability"] == prob) & (risks["impact"] == imp)
            ]
            risk_list = [
                {
                    "risk_id": row["risk_id"],
                    "title": row["title"],
                    "project_id": row["project_id"],
                    "status": row["status"],
                }
                for _, row in subset.iterrows()
            ]
            cells.append({
                "probability": prob,
                "impact": imp,
                "risk_score": score,
                "severity": sev,
                "count": len(risk_list),
                "risks": risk_list,
            })

    return {"heatmap": cells}


# ---------------------------------------------------------------------------
# Deep Analytics
# ---------------------------------------------------------------------------

def get_deep_analytics(conn=None) -> dict:
    """Compute descriptive statistics, correlations, trends, and residual comparisons."""
    _own = conn is None
    if _own:
        conn = get_connection()
    try:
        projects, risks, mitigations, history = _load_dataframes(conn)
    finally:
        if _own:
            conn.close()

    # --- Descriptive stats on risk_score ---
    risk_scores = risks["risk_score"].dropna().astype(float) if len(risks) else pd.Series([], dtype=float)
    def _describe(series: pd.Series) -> dict:
        if series.empty:
            return {"count": 0, "mean": None, "median": None, "std": None,
                    "min": None, "max": None, "q25": None, "q75": None}
        return _clean_dict({
            "count": int(series.count()),
            "mean": round(float(series.mean()), 3),
            "median": round(float(series.median()), 3),
            "std": round(float(series.std()), 3) if series.count() > 1 else 0.0,
            "min": float(series.min()),
            "max": float(series.max()),
            "q25": round(float(series.quantile(0.25)), 3),
            "q75": round(float(series.quantile(0.75)), 3),
        })

    risk_score_stats = _describe(risk_scores)

    budgets = projects["budget"].dropna().astype(float) if len(projects) else pd.Series([], dtype=float)
    budget_stats = _describe(budgets)

    # --- New vs Resolved risks over time (by month of created_at) ---
    new_vs_resolved: list[dict] = []
    if len(risks) and "created_at" in risks.columns:
        r = risks.copy()
        r["created_dt"] = pd.to_datetime(r["created_at"], errors="coerce")
        r["month"] = r["created_dt"].dt.strftime("%Y-%m")
        new_counts = r.groupby("month")["risk_id"].count().rename("new")
        resolved = r[r["status"].isin(["Mitigated", "Closed"])]
        res_counts = resolved.groupby("month")["risk_id"].count().rename("resolved")
        combined = pd.concat([new_counts, res_counts], axis=1).fillna(0).reset_index()
        combined.columns = ["month", "new", "resolved"]
        for _, row in combined.iterrows():
            new_vs_resolved.append({
                "month": row["month"],
                "new": int(row["new"]),
                "resolved": int(row["resolved"]),
            })

    # --- Pearson Correlation matrix ---
    correlation_matrix: dict = {}
    if len(risks) >= 3:
        numeric_risk_cols = ["probability", "impact", "risk_score"]
        available = [c for c in numeric_risk_cols if c in risks.columns]
        if available:
            corr_df = risks[available].dropna().astype(float)
            if len(corr_df) >= 3:
                corr = corr_df.corr(method="pearson")
                for col in corr.columns:
                    correlation_matrix[col] = {
                        row: _clean(round(float(corr.loc[row, col]), 4))
                        for row in corr.index
                    }

    # --- Before/After residual comparisons by project ---
    residual_by_project: list[dict] = []
    if len(risks) and len(mitigations):
        merged = risks.merge(
            mitigations[["risk_id", "residual_risk_score", "effectiveness_score"]],
            on="risk_id", how="left",
        )
        proj_residual = merged.groupby("project_id").agg(
            original_exposure=("risk_score", "sum"),
            residual_exposure=("residual_risk_score", lambda x: x.dropna().sum()),
        ).reset_index()
        for _, row in proj_residual.iterrows():
            orig = float(row["original_exposure"])
            resid = float(row["residual_exposure"]) if not pd.isna(row["residual_exposure"]) else orig
            residual_by_project.append(_clean_dict({
                "project_id": row["project_id"],
                "original_exposure": orig,
                "residual_exposure": resid,
                "reduction": round(orig - resid, 2),
                "reduction_pct": round((orig - resid) / orig * 100, 1) if orig > 0 else 0.0,
            }))

    # --- Before/After by category ---
    residual_by_category: list[dict] = []
    if len(risks) and len(mitigations):
        cat_merged = risks.merge(
            mitigations[["risk_id", "residual_risk_score"]],
            on="risk_id", how="left",
        )
        cat_grp = cat_merged.groupby("category").agg(
            original_exposure=("risk_score", "sum"),
            residual_exposure=("residual_risk_score", lambda x: x.dropna().sum()),
        ).reset_index()
        for _, row in cat_grp.iterrows():
            orig = float(row["original_exposure"])
            resid = float(row["residual_exposure"]) if not pd.isna(row["residual_exposure"]) else orig
            residual_by_category.append(_clean_dict({
                "category": row["category"],
                "original_exposure": orig,
                "residual_exposure": resid,
                "reduction": round(orig - resid, 2),
                "reduction_pct": round((orig - resid) / orig * 100, 1) if orig > 0 else 0.0,
            }))

    return {
        "risk_score_statistics": risk_score_stats,
        "budget_statistics": budget_stats,
        "new_vs_resolved_risks": new_vs_resolved,
        "correlation_matrix": correlation_matrix,
        "residual_by_project": residual_by_project,
        "residual_by_category": residual_by_category,
    }


# ---------------------------------------------------------------------------
# Mitigation Summary
# ---------------------------------------------------------------------------

def get_mitigation_summary(conn=None) -> dict:
    """Aggregate mitigation status counts, avg effectiveness, and residual reduction."""
    _own = conn is None
    if _own:
        conn = get_connection()
    try:
        risks = pd.read_sql_query("SELECT risk_id, risk_score FROM risks", conn)
        mitigations = pd.read_sql_query("SELECT * FROM mitigations", conn)
    finally:
        if _own:
            conn.close()

    statuses = ["Pending", "In Progress", "Completed", "Overdue"]
    total = len(mitigations)

    if total:
        status_counts = {s: int((mitigations["status"] == s).sum()) for s in statuses}
        avg_effectiveness = _clean(round(float(mitigations["effectiveness_score"].mean()), 2))
        avg_residual = _clean(round(float(mitigations["residual_risk_score"].mean()), 2))
        # Reduction: compare risk_score of associated risks vs residual_risk_score
        # Rename risks column to avoid ambiguity after merge
        risks_renamed = risks.rename(columns={"risk_score": "orig_risk_score"})
        merged = mitigations.merge(risks_renamed, on="risk_id", how="left")
        merged = merged.dropna(subset=["orig_risk_score", "residual_risk_score"])
        if len(merged):
            avg_original = float(merged["orig_risk_score"].mean())
            avg_res_merged = float(merged["residual_risk_score"].mean())
            avg_score_reduction = _clean(round(avg_original - avg_res_merged, 2))
            avg_reduction_pct = _clean(
                round((avg_original - avg_res_merged) / avg_original * 100, 1)
                if avg_original > 0 else 0.0
            )
        else:
            avg_score_reduction = None
            avg_reduction_pct = None
    else:
        status_counts = {s: 0 for s in statuses}
        avg_effectiveness = None
        avg_residual = None
        avg_score_reduction = None
        avg_reduction_pct = None

    return {
        "total_mitigations": total,
        "status_counts": status_counts,
        "avg_effectiveness_score": avg_effectiveness,
        "avg_residual_risk_score": avg_residual,
        "avg_score_reduction": avg_score_reduction,
        "avg_reduction_pct": avg_reduction_pct,
    }


# ---------------------------------------------------------------------------
# Smart Insights
# ---------------------------------------------------------------------------

def get_smart_insights(conn=None) -> dict:
    """Generate data-driven, never-hardcoded analytical observations.

    Covers 6 insight categories:
    1. Highest-risk projects
    2. Most common risk categories
    3. Departments with elevated risk
    4. Increasing risk trends
    5. Overdue mitigations
    6. Ineffective mitigation strategies
    """
    _own = conn is None
    if _own:
        conn = get_connection()
    try:
        projects, risks, mitigations, history = _load_dataframes(conn)
    finally:
        if _own:
            conn.close()

    today = _today()
    insights: list[dict] = []

    # 1 — Highest-risk projects
    if len(risks) and len(projects):
        proj_scores = risks.groupby("project_id")["risk_score"].sum().reset_index()
        proj_scores.columns = ["project_id", "total_score"]
        proj_scores = proj_scores.merge(
            projects[["project_id", "project_name"]], on="project_id", how="left"
        )
        top_proj = proj_scores.nlargest(3, "total_score")
        for _, row in top_proj.iterrows():
            insights.append({
                "type": "high_risk_project",
                "severity": "Critical" if row["total_score"] > 50 else "High",
                "message": (
                    f"Project '{row['project_name']}' (ID: {row['project_id']}) has the highest "
                    f"cumulative risk exposure of {int(row['total_score'])}."
                ),
                "project_id": row["project_id"],
                "value": int(row["total_score"]),
            })

    # 2 — Most common risk categories
    if len(risks):
        cat_counts = risks["category"].value_counts()
        total_r = len(risks)
        for cat, cnt in cat_counts.head(3).items():
            pct = round(cnt / total_r * 100, 1)
            insights.append({
                "type": "common_category",
                "severity": "Medium",
                "message": (
                    f"'{cat}' is the most prevalent risk category with {int(cnt)} risks "
                    f"({pct}% of all risks)."
                ),
                "category": cat,
                "count": int(cnt),
                "percentage": pct,
            })
            break  # only top-1

    # 3 — Departments with elevated risk
    if len(risks) and len(projects):
        merged = risks.merge(
            projects[["project_id", "department"]], on="project_id", how="left"
        )
        dept_avg = merged.groupby("department")["risk_score"].mean().reset_index()
        overall_avg = float(merged["risk_score"].mean())
        elevated = dept_avg[dept_avg["risk_score"] > overall_avg * 1.1]
        for _, row in elevated.iterrows():
            insights.append({
                "type": "elevated_department_risk",
                "severity": "High",
                "message": (
                    f"Department '{row['department']}' has an average risk score of "
                    f"{round(float(row['risk_score']), 1)} which is above the portfolio average "
                    f"of {round(overall_avg, 1)}."
                ),
                "department": row["department"],
                "avg_score": round(float(row["risk_score"]), 1),
                "portfolio_avg": round(overall_avg, 1),
            })

    # 4 — Increasing risk trends (last 3 months from history)
    if len(history) >= 3:
        history["recorded_date"] = pd.to_datetime(history["recorded_date"], errors="coerce")
        monthly = (
            history.groupby(history["recorded_date"].dt.strftime("%Y-%m"))["risk_score"]
            .mean()
            .reset_index()
        )
        monthly.columns = ["month", "avg_score"]
        monthly = monthly.sort_values("month").tail(3)
        if len(monthly) >= 2:
            first_avg = float(monthly.iloc[0]["avg_score"])
            last_avg = float(monthly.iloc[-1]["avg_score"])
            if last_avg > first_avg * 1.05:
                change_pct = round((last_avg - first_avg) / first_avg * 100, 1) if first_avg > 0 else 0.0
                insights.append({
                    "type": "increasing_risk_trend",
                    "severity": "High",
                    "message": (
                        f"Portfolio average risk score has increased by {change_pct}% over the "
                        f"past {len(monthly)} months (from {round(first_avg, 1)} to {round(last_avg, 1)})."
                    ),
                    "change_pct": change_pct,
                    "from_avg": round(first_avg, 1),
                    "to_avg": round(last_avg, 1),
                })

    # 5 — Overdue mitigations
    if len(mitigations):
        overdue = mitigations[mitigations["status"] == "Overdue"]
        if "deadline" in mitigations.columns:
            mitigations["deadline_dt"] = pd.to_datetime(
                mitigations["deadline"], errors="coerce"
            ).dt.date
            past_due = mitigations[
                (mitigations["status"] != "Completed")
                & (mitigations["deadline_dt"] < today)
            ]
            overdue_count = max(len(overdue), len(past_due))
        else:
            overdue_count = len(overdue)

        if overdue_count > 0:
            insights.append({
                "type": "overdue_mitigations",
                "severity": "High",
                "message": (
                    f"There are {overdue_count} overdue mitigation action(s) that require "
                    f"immediate attention."
                ),
                "count": overdue_count,
            })

    # 6 — Ineffective mitigation strategies
    if len(mitigations):
        # Use the risks DataFrame already loaded above (conn may be closed by now)
        risks_scores = risks[["risk_id", "risk_score"]]
        merged_mit = mitigations.merge(risks_scores, on="risk_id", how="left")
        # Ineffective: low effectiveness AND residual score close to original
        low_eff = merged_mit[
            (merged_mit["effectiveness_score"] < 30)
            & (
                merged_mit["residual_risk_score"]
                >= merged_mit["risk_score"] * 0.85
            )
        ]
        if len(low_eff) > 0:
            insights.append({
                "type": "ineffective_mitigations",
                "severity": "Medium",
                "message": (
                    f"{len(low_eff)} mitigation action(s) have low effectiveness scores "
                    f"(<30) with minimal risk score reduction. Review and update these strategies."
                ),
                "count": len(low_eff),
                "mitigation_ids": low_eff["mitigation_id"].tolist(),
            })

    return {"insights": insights, "total_insights": len(insights)}


# ---------------------------------------------------------------------------
# What-If Simulation
# ---------------------------------------------------------------------------

def run_what_if_simulation(
    risk_id: str | None,
    simulated_probability: int,
    simulated_impact: int,
    simulated_effectiveness: float,
    baseline_probability: int | None = None,
    baseline_impact: int | None = None,
    conn=None,
) -> dict:
    """Run a what-if simulation without touching the database.

    If risk_id is supplied, fetch original probability/impact from the DB.
    Otherwise use baseline_probability / baseline_impact as the original values.

    Returns original vs simulated scores, severities, residual scores, and
    portfolio exposure delta.
    """
    _own = conn is None
    if _own:
        conn = get_connection()
    try:
        if risk_id:
            row = conn.execute(
                "SELECT probability, impact, risk_score, severity FROM risks WHERE risk_id = ?",
                (risk_id,),
            ).fetchone()
            if row is None:
                return {"error": f"risk_id '{risk_id}' not found"}
            orig_prob = int(row["probability"])
            orig_impact = int(row["impact"])
        else:
            if baseline_probability is None or baseline_impact is None:
                return {"error": "Provide risk_id OR both baseline_probability and baseline_impact"}
            orig_prob = baseline_probability
            orig_impact = baseline_impact

        total_exposure_row = conn.execute(
            "SELECT COALESCE(SUM(risk_score), 0) FROM risks"
        ).fetchone()
        total_exposure = float(total_exposure_row[0]) if total_exposure_row else 0.0
    finally:
        if _own:
            conn.close()

    # Compute original scores
    orig_score = compute_risk_score(orig_prob, orig_impact)
    orig_severity = compute_severity(orig_score)
    orig_residual = round(orig_score * (1 - simulated_effectiveness / 100), 2)

    # Compute simulated scores
    sim_score = compute_risk_score(simulated_probability, simulated_impact)
    sim_severity = compute_severity(sim_score)
    sim_residual = round(sim_score * (1 - simulated_effectiveness / 100), 2)

    # Portfolio exposure delta: difference in this risk's score only
    exposure_delta = round(sim_score - orig_score, 2)
    new_total_exposure = round(total_exposure + exposure_delta, 2)

    return {
        "risk_id": risk_id,
        "original": {
            "probability": orig_prob,
            "impact": orig_impact,
            "risk_score": orig_score,
            "severity": orig_severity,
            "residual_risk_score": _clean(orig_residual),
        },
        "simulated": {
            "probability": simulated_probability,
            "impact": simulated_impact,
            "risk_score": sim_score,
            "severity": sim_severity,
            "residual_risk_score": _clean(sim_residual),
            "effectiveness": simulated_effectiveness,
        },
        "portfolio": {
            "original_total_exposure": total_exposure,
            "exposure_delta": exposure_delta,
            "simulated_total_exposure": new_total_exposure,
        },
        "db_modified": False,
    }
