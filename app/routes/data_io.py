"""
app/routes/data_io.py
---------------------
Data I/O router for PRMAMS — Phase 4.

Provides:
  - CSV export endpoints (projects, risks, mitigations, project detail, summary)
  - CSV template downloads (projects, risks, mitigations)
  - CSV upload with full row-level validation and transactional safety
  - Synthetic data reset

All export endpoints stream live SQLite data as text/csv attachments.
All upload endpoints validate every row before writing a single database row.
"""

from __future__ import annotations

import csv
import io
import json
import uuid
from datetime import date, datetime
from typing import Optional

import pandas as pd
from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from fastapi.responses import StreamingResponse

from app.auth import require_admin
from app.db.database import compute_risk_score, compute_severity, get_connection
from app.db.seed_data import seed_database

router = APIRouter(prefix="/api/data", tags=["data"])

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

RISK_CATEGORIES = {
    "Financial", "Technical", "Operational", "Resource",
    "Schedule", "Security", "Environmental", "Compliance",
}
PROJECT_STATUSES   = {"Planning", "Active", "On Hold", "Completed", "At Risk"}
PROJECT_PRIORITIES = {"Low", "Medium", "High", "Critical"}
RISK_STATUSES      = {"Open", "Monitoring", "Mitigated", "Closed", "Escalated"}
MIT_STATUSES       = {"Pending", "In Progress", "Completed", "Overdue"}

# Required columns per entity (ID columns are optional on upload)
_PROJECTS_REQUIRED = [
    "project_name", "department", "project_manager",
    "start_date", "expected_completion_date", "budget", "status", "priority",
]
_RISKS_REQUIRED = [
    "project_id", "title", "category",
    "probability", "impact", "risk_owner", "identification_date", "status",
]
_MITS_REQUIRED = [
    "risk_id", "action_title", "assigned_to", "deadline",
    "progress", "status", "effectiveness_score",
    "residual_probability", "residual_impact",
]

# ---------------------------------------------------------------------------
# Shared helper: build a StreamingResponse for CSV
# ---------------------------------------------------------------------------

def _csv_response(rows: list[dict], filename: str) -> StreamingResponse:
    """Convert a list of dicts to a streaming CSV attachment."""
    if not rows:
        output = io.StringIO()
        writer = csv.writer(output)
        writer.writerow([])
        output.seek(0)
        return StreamingResponse(
            iter([output.getvalue()]),
            media_type="text/csv",
            headers={"Content-Disposition": f'attachment; filename="{filename}"'},
        )

    output = io.StringIO()
    writer = csv.DictWriter(output, fieldnames=list(rows[0].keys()))
    writer.writeheader()
    writer.writerows(rows)
    output.seek(0)
    return StreamingResponse(
        iter([output.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


# ===========================================================================
# CSV EXPORT ENDPOINTS
# ===========================================================================

@router.get("/export/projects", summary="Export all projects as CSV")
def export_projects(department: Optional[str] = None, status: Optional[str] = None):
    """Export all projects with live aggregated risk metrics.

    Optional query params: ``department``, ``status``.
    Returns a CSV attachment with risk counts, critical counts, avg risk score,
    total exposure, and mitigation completion rate per project.
    """
    with get_connection() as conn:
        # Build filter clauses
        clauses, params = [], []
        if department:
            clauses.append("p.department = ?")
            params.append(department)
        if status:
            clauses.append("p.status = ?")
            params.append(status)
        where = ("WHERE " + " AND ".join(clauses)) if clauses else ""

        rows = conn.execute(
            f"""
            SELECT
                p.project_id,
                p.project_name,
                p.department,
                p.project_manager,
                p.status,
                p.priority,
                p.budget,
                p.start_date,
                p.expected_completion_date,
                COUNT(r.risk_id)                                      AS risk_count,
                SUM(CASE WHEN r.severity='Critical' THEN 1 ELSE 0 END) AS critical_count,
                ROUND(AVG(r.risk_score), 2)                           AS avg_risk_score,
                COALESCE(SUM(r.risk_score), 0)                        AS total_exposure,
                ROUND(
                    100.0 * SUM(CASE WHEN m.status='Completed' THEN 1 ELSE 0 END)
                    / NULLIF(COUNT(m.mitigation_id), 0), 1
                )                                                      AS mitigation_completion_pct
            FROM projects p
            LEFT JOIN risks r       ON r.project_id = p.project_id
            LEFT JOIN mitigations m ON m.risk_id    = r.risk_id
            {where}
            GROUP BY p.project_id
            ORDER BY p.project_id
            """,
            params,
        ).fetchall()

    result = [dict(r) for r in rows]
    return _csv_response(result, "projects_export.csv")


@router.get("/export/project/{project_id}", summary="Export single project report as CSV")
def export_project_detail(project_id: str):
    """Export a comprehensive CSV for one project: summary + risks + mitigations.

    Returns 404 if the project does not exist.
    """
    with get_connection() as conn:
        proj = conn.execute(
            "SELECT * FROM projects WHERE project_id = ?", (project_id,)
        ).fetchone()
        if proj is None:
            raise HTTPException(status_code=404, detail=f"Project '{project_id}' not found.")

        risks = conn.execute(
            "SELECT * FROM risks WHERE project_id = ? ORDER BY risk_id",
            (project_id,),
        ).fetchall()

        risk_ids = [r["risk_id"] for r in risks]
        mits: list = []
        if risk_ids:
            placeholders = ",".join("?" * len(risk_ids))
            mits = conn.execute(
                f"SELECT * FROM mitigations WHERE risk_id IN ({placeholders}) ORDER BY mitigation_id",
                risk_ids,
            ).fetchall()

    rows: list[dict] = []

    # Section header rows use a "section" key to label them
    proj_dict = dict(proj)
    proj_dict["_section"] = "PROJECT_SUMMARY"
    rows.append(proj_dict)

    for r in risks:
        d = dict(r)
        d["_section"] = "RISK"
        rows.append(d)

    for m in mits:
        d = dict(m)
        d["_section"] = "MITIGATION"
        rows.append(d)

    # Normalise fieldnames: union of all keys
    all_keys: list[str] = ["_section"]
    seen: set = {"_section"}
    for row in rows:
        for k in row:
            if k not in seen:
                all_keys.append(k)
                seen.add(k)

    # Fill missing keys with empty string
    normalised = [{k: row.get(k, "") for k in all_keys} for row in rows]

    output = io.StringIO()
    writer = csv.DictWriter(output, fieldnames=all_keys)
    writer.writeheader()
    writer.writerows(normalised)
    output.seek(0)

    safe_id = project_id.replace("/", "_")
    return StreamingResponse(
        iter([output.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="project_{safe_id}_report.csv"'},
    )


@router.get("/export/risks", summary="Export risk register as CSV")
def export_risks(
    project_id: Optional[str] = None,
    category:   Optional[str] = None,
    severity:   Optional[str] = None,
    status:     Optional[str] = None,
):
    """Export the full risk register joined with project_name and department.

    Optional filters: ``project_id``, ``category``, ``severity``, ``status``.
    """
    with get_connection() as conn:
        clauses, params = [], []
        if project_id:
            clauses.append("r.project_id = ?")
            params.append(project_id)
        if category:
            clauses.append("r.category = ?")
            params.append(category)
        if severity:
            clauses.append("r.severity = ?")
            params.append(severity)
        if status:
            clauses.append("r.status = ?")
            params.append(status)
        where = ("WHERE " + " AND ".join(clauses)) if clauses else ""

        rows = conn.execute(
            f"""
            SELECT
                r.risk_id,
                r.project_id,
                p.project_name,
                p.department,
                r.title,
                r.description,
                r.category,
                r.probability,
                r.impact,
                r.risk_score,
                r.severity,
                r.risk_owner,
                r.identification_date,
                r.expected_occurrence_date,
                r.status,
                r.mitigation_strategy,
                r.created_at,
                r.updated_at
            FROM risks r
            JOIN projects p ON p.project_id = r.project_id
            {where}
            ORDER BY r.risk_id
            """,
            params,
        ).fetchall()

    return _csv_response([dict(r) for r in rows], "risks_export.csv")


@router.get("/export/mitigations", summary="Export mitigations as CSV")
def export_mitigations():
    """Export the full mitigation register joined with risk title, original scores, and project_name."""
    with get_connection() as conn:
        rows = conn.execute(
            """
            SELECT
                m.mitigation_id,
                m.risk_id,
                r.title           AS risk_title,
                r.project_id,
                p.project_name,
                r.risk_score      AS original_risk_score,
                m.action_title,
                m.assigned_to,
                m.deadline,
                m.progress,
                m.status,
                m.effectiveness_score,
                m.residual_probability,
                m.residual_impact,
                m.residual_risk_score,
                m.notes,
                m.created_at,
                m.updated_at
            FROM mitigations m
            JOIN risks r    ON r.risk_id    = m.risk_id
            JOIN projects p ON p.project_id = r.project_id
            ORDER BY m.mitigation_id
            """
        ).fetchall()

    return _csv_response([dict(r) for r in rows], "mitigations_export.csv")


@router.get("/export/summary", summary="Export analytical portfolio summary as CSV")
def export_summary():
    """Export a multi-section analytical summary CSV with portfolio KPIs and breakdowns."""
    with get_connection() as conn:
        total_projects = conn.execute("SELECT COUNT(*) FROM projects").fetchone()[0]
        total_risks    = conn.execute("SELECT COUNT(*) FROM risks").fetchone()[0]
        total_mits     = conn.execute("SELECT COUNT(*) FROM mitigations").fetchone()[0]
        avg_score      = conn.execute("SELECT ROUND(AVG(risk_score),2) FROM risks").fetchone()[0]
        critical_count = conn.execute(
            "SELECT COUNT(*) FROM risks WHERE severity='Critical'"
        ).fetchone()[0]
        completed_mits = conn.execute(
            "SELECT COUNT(*) FROM mitigations WHERE status='Completed'"
        ).fetchone()[0]

        severity_rows = conn.execute(
            "SELECT severity, COUNT(*) AS count FROM risks GROUP BY severity ORDER BY severity"
        ).fetchall()

        category_rows = conn.execute(
            "SELECT category, COUNT(*) AS count, ROUND(AVG(risk_score),2) AS avg_score "
            "FROM risks GROUP BY category ORDER BY category"
        ).fetchall()

        dept_rows = conn.execute(
            """
            SELECT p.department,
                   COUNT(r.risk_id)                                       AS risk_count,
                   COALESCE(SUM(r.risk_score), 0)                         AS total_exposure,
                   ROUND(AVG(r.risk_score), 2)                            AS avg_score,
                   SUM(CASE WHEN r.severity='Critical' THEN 1 ELSE 0 END) AS critical_risks
            FROM projects p
            LEFT JOIN risks r ON r.project_id = p.project_id
            GROUP BY p.department
            ORDER BY total_exposure DESC
            """
        ).fetchall()

        insights_rows = conn.execute(
            """
            SELECT p.project_id, p.project_name, p.department,
                   COUNT(r.risk_id) AS risk_count,
                   SUM(CASE WHEN r.severity='Critical' THEN 1 ELSE 0 END) AS critical_count,
                   COALESCE(SUM(r.risk_score), 0) AS total_exposure
            FROM projects p
            LEFT JOIN risks r ON r.project_id = p.project_id
            GROUP BY p.project_id
            ORDER BY total_exposure DESC
            LIMIT 5
            """
        ).fetchall()

    mitigation_rate = round(100.0 * completed_mits / total_mits, 1) if total_mits else 0.0

    rows: list[dict] = []

    # Section 1: Portfolio KPIs
    rows.append({"section": "PORTFOLIO_KPIS", "metric": "total_projects",         "value": total_projects})
    rows.append({"section": "PORTFOLIO_KPIS", "metric": "total_risks",             "value": total_risks})
    rows.append({"section": "PORTFOLIO_KPIS", "metric": "total_mitigations",       "value": total_mits})
    rows.append({"section": "PORTFOLIO_KPIS", "metric": "avg_risk_score",          "value": avg_score})
    rows.append({"section": "PORTFOLIO_KPIS", "metric": "critical_risk_count",     "value": critical_count})
    rows.append({"section": "PORTFOLIO_KPIS", "metric": "mitigation_completion_pct", "value": mitigation_rate})

    # Section 2: Severity breakdown
    for sr in severity_rows:
        rows.append({"section": "SEVERITY_BREAKDOWN", "metric": sr["severity"], "value": sr["count"]})

    # Section 3: Category breakdown
    for cr in category_rows:
        rows.append({
            "section": "CATEGORY_BREAKDOWN",
            "metric": cr["category"],
            "value": cr["count"],
            "extra": cr["avg_score"],
        })

    # Section 4: Department exposure
    for dr in dept_rows:
        rows.append({
            "section": "DEPARTMENT_EXPOSURE",
            "metric": dr["department"],
            "value": dr["risk_count"],
            "extra": dr["total_exposure"],
            "extra2": dr["avg_score"],
            "extra3": dr["critical_risks"],
        })

    # Section 5: Top 5 highest exposure projects
    for ir in insights_rows:
        rows.append({
            "section": "TOP_EXPOSURE_PROJECTS",
            "metric": ir["project_id"],
            "value": ir["total_exposure"],
            "extra": ir["project_name"],
            "extra2": ir["critical_count"],
        })

    # Normalise all keys
    all_keys: list[str] = []
    seen: set = set()
    for row in rows:
        for k in row:
            if k not in seen:
                all_keys.append(k)
                seen.add(k)

    normalised = [{k: row.get(k, "") for k in all_keys} for row in rows]

    output = io.StringIO()
    writer = csv.DictWriter(output, fieldnames=all_keys)
    writer.writeheader()
    writer.writerows(normalised)
    output.seek(0)

    return StreamingResponse(
        iter([output.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": 'attachment; filename="portfolio_summary.csv"'},
    )


# ===========================================================================
# CSV TEMPLATE ENDPOINTS
# ===========================================================================

_TEMPLATES: dict[str, tuple[list[str], list[dict]]] = {
    "projects": (
        [
            "project_id", "project_name", "description", "department",
            "project_manager", "start_date", "expected_completion_date",
            "budget", "status", "priority",
        ],
        [{
            "project_id": "PRJ-999",
            "project_name": "Example Cloud Migration",
            "description": "Migrate on-premises workloads to AWS.",
            "department": "Information Technology",
            "project_manager": "Jane Smith",
            "start_date": "2025-01-15",
            "expected_completion_date": "2025-12-31",
            "budget": "500000",
            "status": "Active",
            "priority": "High",
        }],
    ),
    "risks": (
        [
            "risk_id", "project_id", "title", "description", "category",
            "probability", "impact", "risk_owner", "identification_date",
            "expected_occurrence_date", "status", "mitigation_strategy",
        ],
        [{
            "risk_id": "RSK-999",
            "project_id": "PRJ-001",
            "title": "Integration Failure",
            "description": "New system fails to integrate with existing ERP.",
            "category": "Technical",
            "probability": "3",
            "impact": "4",
            "risk_owner": "John Doe",
            "identification_date": "2025-02-01",
            "expected_occurrence_date": "2025-06-15",
            "status": "Open",
            "mitigation_strategy": "Implement adapter layer and integration tests.",
        }],
    ),
    "mitigations": (
        [
            "mitigation_id", "risk_id", "action_title", "assigned_to", "deadline",
            "progress", "status", "effectiveness_score",
            "residual_probability", "residual_impact", "notes",
        ],
        [{
            "mitigation_id": "MIT-999",
            "risk_id": "RSK-001",
            "action_title": "Deploy automated regression testing",
            "assigned_to": "Alice Johnson",
            "deadline": "2025-05-30",
            "progress": "50",
            "status": "In Progress",
            "effectiveness_score": "75",
            "residual_probability": "2",
            "residual_impact": "3",
            "notes": "CI pipeline configured; full suite pending.",
        }],
    ),
}


@router.get("/template/{entity}", summary="Download a CSV upload template")
def download_template(entity: str):
    """Return a downloadable CSV template with headers and one example row.

    ``entity`` must be one of: ``projects``, ``risks``, ``mitigations``.
    """
    if entity not in _TEMPLATES:
        raise HTTPException(
            status_code=404,
            detail=f"Unknown entity '{entity}'. Choose from: projects, risks, mitigations.",
        )
    headers, example_rows = _TEMPLATES[entity]
    output = io.StringIO()
    writer = csv.DictWriter(output, fieldnames=headers, extrasaction="ignore")
    writer.writeheader()
    writer.writerows(example_rows)
    output.seek(0)
    return StreamingResponse(
        iter([output.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="template_{entity}.csv"'},
    )


# ===========================================================================
# CSV UPLOAD WITH VALIDATION
# ===========================================================================

class _ValidationError(Exception):
    """Carries a list of row-level error dicts."""
    def __init__(self, errors: list[dict]):
        self.errors = errors


def _read_csv_bytes(raw: bytes) -> pd.DataFrame:
    """Decode CSV bytes (UTF-8 → Latin-1 fallback) into a DataFrame."""
    for enc in ("utf-8", "latin-1"):
        try:
            return pd.read_csv(io.BytesIO(raw), encoding=enc, dtype=str, keep_default_na=False)
        except UnicodeDecodeError:
            continue
    raise ValueError("Cannot decode the uploaded file. Use UTF-8 or Latin-1 encoding.")


def _check_required_columns(df: pd.DataFrame, required: list[str], entity: str) -> None:
    """Raise HTTPException 422 if any required columns are missing."""
    # Strip whitespace from column names
    df.columns = [c.strip() for c in df.columns]
    missing = [c for c in required if c not in df.columns]
    if missing:
        raise HTTPException(
            status_code=422,
            detail={
                "message": f"Missing required columns for entity '{entity}'.",
                "missing_columns": missing,
            },
        )


def _err(row_num: int, column: str, message: str) -> dict:
    return {"row": row_num, "column": column, "message": f"Row {row_num}, column '{column}': {message}"}


def _validate_projects(df: pd.DataFrame) -> list[dict]:
    """Validate every row of a projects DataFrame. Return list of error dicts."""
    errors: list[dict] = []
    for i, row in df.iterrows():
        n = i + 2  # 1-based, header is row 1

        if not str(row.get("project_name", "")).strip():
            errors.append(_err(n, "project_name", "must not be empty"))

        dept = str(row.get("department", "")).strip()
        if not dept:
            errors.append(_err(n, "department", "must not be empty"))

        if not str(row.get("project_manager", "")).strip():
            errors.append(_err(n, "project_manager", "must not be empty"))

        for date_col in ("start_date", "expected_completion_date"):
            val = str(row.get(date_col, "")).strip()
            if not val:
                errors.append(_err(n, date_col, "must not be empty"))
            else:
                try:
                    datetime.strptime(val, "%Y-%m-%d")
                except ValueError:
                    errors.append(_err(n, date_col, "must be a valid date in YYYY-MM-DD format"))

        budget_val = str(row.get("budget", "")).strip()
        try:
            b = float(budget_val)
            if b < 0:
                errors.append(_err(n, "budget", "must be >= 0"))
        except ValueError:
            errors.append(_err(n, "budget", "must be a numeric value >= 0"))

        status = str(row.get("status", "")).strip()
        if status not in PROJECT_STATUSES:
            errors.append(_err(n, "status", f"must be one of {sorted(PROJECT_STATUSES)}"))

        priority = str(row.get("priority", "")).strip()
        if priority not in PROJECT_PRIORITIES:
            errors.append(_err(n, "priority", f"must be one of {sorted(PROJECT_PRIORITIES)}"))

    return errors


def _validate_risks(df: pd.DataFrame, conn) -> list[dict]:
    """Validate every row of a risks DataFrame. Returns list of error dicts."""
    errors: list[dict] = []

    # Pre-fetch valid project IDs for FK check
    valid_pids = {
        r[0] for r in conn.execute("SELECT project_id FROM projects").fetchall()
    }

    for i, row in df.iterrows():
        n = i + 2

        pid = str(row.get("project_id", "")).strip()
        if not pid:
            errors.append(_err(n, "project_id", "must not be empty"))
        elif pid not in valid_pids:
            errors.append(_err(n, "project_id", f"project '{pid}' does not exist in the database"))

        if not str(row.get("title", "")).strip():
            errors.append(_err(n, "title", "must not be empty"))

        cat = str(row.get("category", "")).strip()
        if cat not in RISK_CATEGORIES:
            errors.append(_err(n, "category", f"must be one of {sorted(RISK_CATEGORIES)}"))

        for int_col, lo, hi in [("probability", 1, 5), ("impact", 1, 5)]:
            val = str(row.get(int_col, "")).strip()
            try:
                v = int(float(val))
                if not (lo <= v <= hi):
                    errors.append(_err(n, int_col, f"must be between {lo} and {hi}"))
            except ValueError:
                errors.append(_err(n, int_col, f"must be an integer between {lo} and {hi}"))

        if not str(row.get("risk_owner", "")).strip():
            errors.append(_err(n, "risk_owner", "must not be empty"))

        id_date = str(row.get("identification_date", "")).strip()
        if not id_date:
            errors.append(_err(n, "identification_date", "must not be empty"))
        else:
            try:
                datetime.strptime(id_date, "%Y-%m-%d")
            except ValueError:
                errors.append(_err(n, "identification_date", "must be a valid date in YYYY-MM-DD format"))

        occ_date = str(row.get("expected_occurrence_date", "")).strip()
        if occ_date:
            try:
                datetime.strptime(occ_date, "%Y-%m-%d")
            except ValueError:
                errors.append(_err(n, "expected_occurrence_date", "must be a valid date in YYYY-MM-DD format"))

        status = str(row.get("status", "")).strip()
        if status not in RISK_STATUSES:
            errors.append(_err(n, "status", f"must be one of {sorted(RISK_STATUSES)}"))

    return errors


def _validate_mitigations(df: pd.DataFrame, conn) -> list[dict]:
    """Validate every row of a mitigations DataFrame. Returns list of error dicts."""
    errors: list[dict] = []

    valid_rids = {
        r[0] for r in conn.execute("SELECT risk_id FROM risks").fetchall()
    }

    for i, row in df.iterrows():
        n = i + 2

        rid = str(row.get("risk_id", "")).strip()
        if not rid:
            errors.append(_err(n, "risk_id", "must not be empty"))
        elif rid not in valid_rids:
            errors.append(_err(n, "risk_id", f"risk '{rid}' does not exist in the database"))

        if not str(row.get("action_title", "")).strip():
            errors.append(_err(n, "action_title", "must not be empty"))

        if not str(row.get("assigned_to", "")).strip():
            errors.append(_err(n, "assigned_to", "must not be empty"))

        deadline = str(row.get("deadline", "")).strip()
        if not deadline:
            errors.append(_err(n, "deadline", "must not be empty"))
        else:
            try:
                datetime.strptime(deadline, "%Y-%m-%d")
            except ValueError:
                errors.append(_err(n, "deadline", "must be a valid date in YYYY-MM-DD format"))

        for int_col, lo, hi in [
            ("progress", 0, 100),
            ("effectiveness_score", 0, 100),
            ("residual_probability", 1, 5),
            ("residual_impact", 1, 5),
        ]:
            val = str(row.get(int_col, "")).strip()
            try:
                v = int(float(val))
                if not (lo <= v <= hi):
                    errors.append(_err(n, int_col, f"must be between {lo} and {hi}"))
            except ValueError:
                errors.append(_err(n, int_col, f"must be an integer between {lo} and {hi}"))

        status = str(row.get("status", "")).strip()
        if status not in MIT_STATUSES:
            errors.append(_err(n, "status", f"must be one of {sorted(MIT_STATUSES)}"))

    return errors


def _next_id(conn, table: str, id_col: str, prefix: str) -> str:
    """Generate the next sequential ID like PRJ-041, RSK-241, MIT-131."""
    row = conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()
    return f"{prefix}-{row[0] + 1:03d}"


def _insert_projects_df(conn, df: pd.DataFrame) -> int:
    """Insert validated project rows; returns count inserted."""
    count = 0
    for _, row in df.iterrows():
        pid = str(row.get("project_id", "")).strip()
        if not pid:
            pid = _next_id(conn, "projects", "project_id", "PRJ")
        conn.execute(
            """
            INSERT OR REPLACE INTO projects
              (project_id, project_name, description, department, project_manager,
               start_date, expected_completion_date, budget, status, priority)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                pid,
                str(row["project_name"]).strip(),
                str(row.get("description", "")).strip(),
                str(row["department"]).strip(),
                str(row["project_manager"]).strip(),
                str(row["start_date"]).strip(),
                str(row["expected_completion_date"]).strip(),
                float(str(row["budget"]).strip()),
                str(row["status"]).strip(),
                str(row["priority"]).strip(),
            ),
        )
        count += 1
    return count


def _insert_risks_df(conn, df: pd.DataFrame) -> int:
    """Insert validated risk rows; computes risk_score and severity automatically."""
    count = 0
    for _, row in df.iterrows():
        rid = str(row.get("risk_id", "")).strip()
        if not rid:
            rid = _next_id(conn, "risks", "risk_id", "RSK")
        prob   = int(float(str(row["probability"]).strip()))
        impact = int(float(str(row["impact"]).strip()))
        score  = compute_risk_score(prob, impact)
        sev    = compute_severity(score)
        occ_date = str(row.get("expected_occurrence_date", "")).strip() or None
        conn.execute(
            """
            INSERT OR REPLACE INTO risks
              (risk_id, project_id, title, description, category,
               probability, impact, risk_score, severity,
               risk_owner, identification_date, expected_occurrence_date,
               status, mitigation_strategy)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                rid,
                str(row["project_id"]).strip(),
                str(row["title"]).strip(),
                str(row.get("description", "")).strip(),
                str(row["category"]).strip(),
                prob,
                impact,
                score,
                sev,
                str(row["risk_owner"]).strip(),
                str(row["identification_date"]).strip(),
                occ_date,
                str(row["status"]).strip(),
                str(row.get("mitigation_strategy", "")).strip(),
            ),
        )
        count += 1
    return count


def _insert_mitigations_df(conn, df: pd.DataFrame) -> int:
    """Insert validated mitigation rows; computes residual_risk_score automatically."""
    count = 0
    for _, row in df.iterrows():
        mid = str(row.get("mitigation_id", "")).strip()
        if not mid:
            mid = _next_id(conn, "mitigations", "mitigation_id", "MIT")
        res_prob   = int(float(str(row["residual_probability"]).strip()))
        res_impact = int(float(str(row["residual_impact"]).strip()))
        res_score  = compute_risk_score(res_prob, res_impact)
        conn.execute(
            """
            INSERT OR REPLACE INTO mitigations
              (mitigation_id, risk_id, action_title, assigned_to, deadline,
               progress, status, effectiveness_score,
               residual_probability, residual_impact, residual_risk_score, notes)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                mid,
                str(row["risk_id"]).strip(),
                str(row["action_title"]).strip(),
                str(row["assigned_to"]).strip(),
                str(row["deadline"]).strip(),
                int(float(str(row["progress"]).strip())),
                str(row["status"]).strip(),
                int(float(str(row["effectiveness_score"]).strip())),
                res_prob,
                res_impact,
                res_score,
                str(row.get("notes", "")).strip(),
            ),
        )
        count += 1
    return count


@router.post("/upload", summary="Upload and validate a CSV file (Admin only)")
async def upload_csv(
    file:        UploadFile = File(...),
    entity_type: str        = Form(...),
    mode:        str        = Form("append"),
    _admin=Depends(require_admin),
):
    """Upload a CSV file and import it into the database with full row-level validation.

    - ``entity_type``: one of ``projects``, ``risks``, ``mitigations``
    - ``mode``: ``append`` (default) or ``replace`` (truncate table first)

    All rows are validated before **any** database write occurs.
    If any row fails, the endpoint returns HTTP 422 with structured error details
    and leaves the database completely unchanged.
    """
    if entity_type not in ("projects", "risks", "mitigations"):
        raise HTTPException(
            status_code=422,
            detail="entity_type must be one of: projects, risks, mitigations",
        )
    if mode not in ("append", "replace"):
        raise HTTPException(
            status_code=422,
            detail="mode must be 'append' or 'replace'",
        )

    raw = await file.read()
    if not raw.strip():
        raise HTTPException(status_code=422, detail="Uploaded file is empty.")

    try:
        df = _read_csv_bytes(raw)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))

    if df.empty:
        raise HTTPException(status_code=422, detail="Uploaded CSV contains no data rows.")

    # Strip whitespace from all string cells and column names
    df.columns = [c.strip() for c in df.columns]
    df = df.apply(lambda col: col.map(lambda x: x.strip() if isinstance(x, str) else x))

    # --- Validate required columns ---
    if entity_type == "projects":
        required = _PROJECTS_REQUIRED
    elif entity_type == "risks":
        required = _RISKS_REQUIRED
    else:
        required = _MITS_REQUIRED

    _check_required_columns(df, required, entity_type)

    # --- Row-level validation (needs a live DB connection for FK checks) ---
    with get_connection() as conn:
        if entity_type == "projects":
            errors = _validate_projects(df)
        elif entity_type == "risks":
            errors = _validate_risks(df, conn)
        else:
            errors = _validate_mitigations(df, conn)

    if errors:
        raise HTTPException(
            status_code=422,
            detail={"message": "Validation failed. No records were saved.", "errors": errors},
        )

    # --- All rows valid: execute inside a single transaction ---
    filename_label = file.filename or "uploaded_file.csv"

    with get_connection() as conn:
        try:
            conn.execute("BEGIN")

            if mode == "replace":
                if entity_type == "projects":
                    conn.execute("DELETE FROM mitigations")
                    conn.execute("DELETE FROM risks")
                    conn.execute("DELETE FROM projects")
                elif entity_type == "risks":
                    conn.execute("DELETE FROM mitigations")
                    conn.execute("DELETE FROM risks")
                else:
                    conn.execute("DELETE FROM mitigations")

            if entity_type == "projects":
                inserted = _insert_projects_df(conn, df)
            elif entity_type == "risks":
                inserted = _insert_risks_df(conn, df)
            else:
                inserted = _insert_mitigations_df(conn, df)

            # Update dataset_metadata
            counts = {
                "projects":    conn.execute("SELECT COUNT(*) FROM projects").fetchone()[0],
                "risks":       conn.execute("SELECT COUNT(*) FROM risks").fetchone()[0],
                "mitigations": conn.execute("SELECT COUNT(*) FROM mitigations").fetchone()[0],
            }
            conn.execute(
                """INSERT INTO dataset_metadata (source_type, label, seed, record_counts_json)
                   VALUES ('uploaded', ?, NULL, ?)""",
                (f"Uploaded: {filename_label}", json.dumps(counts)),
            )

            conn.commit()
        except Exception as exc:
            conn.rollback()
            raise HTTPException(status_code=500, detail=f"Database error during import: {exc}")

    return {
        "status": "ok",
        "entity_type": entity_type,
        "mode": mode,
        "rows_imported": inserted,
        "filename": filename_label,
        "record_counts": counts,
        "source_type": "uploaded",
    }


# ===========================================================================
# SYNTHETIC RESET
# ===========================================================================

@router.post("/reset-synthetic", summary="Restore the seed-42 synthetic dataset (Admin only)")
def reset_synthetic(_admin=Depends(require_admin)):
    """Wipe all data and restore the deterministic seed-42 synthetic dataset.

    Calls ``seed_database(force=True)`` and returns updated dataset_metadata.
    """
    seed_database(force=True)

    with get_connection() as conn:
        meta = conn.execute(
            "SELECT * FROM dataset_metadata ORDER BY created_at DESC LIMIT 1"
        ).fetchone()
        counts = {
            "projects":    conn.execute("SELECT COUNT(*) FROM projects").fetchone()[0],
            "risks":       conn.execute("SELECT COUNT(*) FROM risks").fetchone()[0],
            "mitigations": conn.execute("SELECT COUNT(*) FROM mitigations").fetchone()[0],
        }

    result = {"status": "ok", "message": "Synthetic dataset restored.", "live_counts": counts}
    if meta:
        m = dict(meta)
        if m.get("record_counts_json"):
            try:
                m["record_counts_json"] = json.loads(m["record_counts_json"])
            except (json.JSONDecodeError, TypeError):
                pass
        result["dataset_metadata"] = m

    return result
