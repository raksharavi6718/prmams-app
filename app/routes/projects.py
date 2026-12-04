"""
app/routes/projects.py
----------------------
CRUD endpoints for the /api/projects resource.

Each project response includes dynamically computed aggregate statistics
calculated directly from the SQLite database (never hardcoded).
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query

from app.auth import require_admin
from app.db.database import get_connection
from app.schemas import ProjectCreate, ProjectUpdate

router = APIRouter(prefix="/api/projects", tags=["projects"])


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------

def _next_project_id(conn) -> str:
    """Generate the next sequential project_id (e.g. PRJ-041)."""
    row = conn.execute(
        "SELECT project_id FROM projects ORDER BY project_id DESC LIMIT 1"
    ).fetchone()
    if row is None:
        return "PRJ-001"
    last_num = int(row["project_id"].split("-")[1])
    return f"PRJ-{last_num + 1:03d}"


def _project_aggregates(conn, project_id: str) -> dict:
    """Return computed statistics for a single project."""
    agg = conn.execute(
        """
        SELECT
            COUNT(*)                                        AS total_risks,
            SUM(CASE WHEN severity = 'Critical' THEN 1 ELSE 0 END) AS critical_risks,
            SUM(CASE WHEN severity = 'High'     THEN 1 ELSE 0 END) AS high_risks,
            ROUND(AVG(risk_score), 2)                       AS avg_risk_score,
            SUM(risk_score)                                 AS total_exposure
        FROM risks
        WHERE project_id = ?
        """,
        (project_id,),
    ).fetchone()

    total_mit = conn.execute(
        """
        SELECT COUNT(*) FROM mitigations m
        JOIN risks r ON m.risk_id = r.risk_id
        WHERE r.project_id = ?
        """,
        (project_id,),
    ).fetchone()[0]

    completed_mit = conn.execute(
        """
        SELECT COUNT(*) FROM mitigations m
        JOIN risks r ON m.risk_id = r.risk_id
        WHERE r.project_id = ? AND m.status = 'Completed'
        """,
        (project_id,),
    ).fetchone()[0]

    mitigation_completion_rate = (
        round(completed_mit / total_mit * 100, 1) if total_mit > 0 else 0.0
    )

    return {
        "total_risks":               agg["total_risks"] or 0,
        "critical_risks":            agg["critical_risks"] or 0,
        "high_risks":                agg["high_risks"] or 0,
        "avg_risk_score":            agg["avg_risk_score"] or 0.0,
        "total_exposure":            agg["total_exposure"] or 0,
        "mitigation_completion_rate": mitigation_completion_rate,
    }


def _row_to_dict(row) -> dict:
    """Convert a sqlite3.Row to a plain dict."""
    return dict(row)


# ---------------------------------------------------------------------------
# GET /api/projects
# ---------------------------------------------------------------------------

@router.get("/", summary="List and search projects")
def list_projects(
    search:     Optional[str] = Query(None, description="Search id, name, description, manager"),
    department: Optional[str] = Query(None),
    status:     Optional[str] = Query(None),
    priority:   Optional[str] = Query(None),
    sort_by:    str           = Query("project_id", description="Column to sort by"),
    sort_dir:   str           = Query("asc", pattern="^(asc|desc)$"),
):
    """Return all projects with optional search, filter, and sort, plus aggregate stats."""
    allowed_sort = {
        "project_id", "project_name", "department", "status",
        "priority", "budget", "start_date", "expected_completion_date",
    }
    if sort_by not in allowed_sort:
        sort_by = "project_id"

    sql = "SELECT * FROM projects WHERE 1=1"
    params: list = []

    if search:
        sql += (
            " AND (project_id LIKE ? OR project_name LIKE ?"
            " OR description LIKE ? OR project_manager LIKE ?)"
        )
        like = f"%{search}%"
        params.extend([like, like, like, like])

    if department:
        sql += " AND department = ?"
        params.append(department)
    if status:
        sql += " AND status = ?"
        params.append(status)
    if priority:
        sql += " AND priority = ?"
        params.append(priority)

    sql += f" ORDER BY {sort_by} {sort_dir.upper()}"

    with get_connection() as conn:
        rows = conn.execute(sql, params).fetchall()
        result = []
        for row in rows:
            d = _row_to_dict(row)
            d.update(_project_aggregates(conn, row["project_id"]))
            result.append(d)

    return result


# ---------------------------------------------------------------------------
# GET /api/projects/{project_id}
# ---------------------------------------------------------------------------

@router.get("/{project_id}", summary="Get project details with risks")
def get_project(project_id: str):
    """Return project details, aggregate stats, and linked risks."""
    with get_connection() as conn:
        row = conn.execute(
            "SELECT * FROM projects WHERE project_id = ?", (project_id,)
        ).fetchone()
        if row is None:
            raise HTTPException(status_code=404, detail=f"Project '{project_id}' not found")

        project = _row_to_dict(row)
        project.update(_project_aggregates(conn, project_id))

        risks = conn.execute(
            "SELECT * FROM risks WHERE project_id = ? ORDER BY risk_score DESC",
            (project_id,),
        ).fetchall()
        project["risks"] = [_row_to_dict(r) for r in risks]

    return project


# ---------------------------------------------------------------------------
# POST /api/projects
# ---------------------------------------------------------------------------

@router.post("/", status_code=201, summary="Create a new project")
def create_project(body: ProjectCreate):
    """Auto-generate project_id and insert the new project."""
    with get_connection() as conn:
        project_id = _next_project_id(conn)
        now = datetime.now(timezone.utc).isoformat(sep=" ", timespec="seconds")
        conn.execute(
            """
            INSERT INTO projects (
                project_id, project_name, description, department,
                project_manager, start_date, expected_completion_date,
                budget, status, priority, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                project_id,
                body.project_name,
                body.description,
                body.department,
                body.project_manager,
                body.start_date.isoformat(),
                body.expected_completion_date.isoformat(),
                body.budget,
                body.status,
                body.priority,
                now,
                now,
            ),
        )
        conn.commit()

        created = _row_to_dict(
            conn.execute(
                "SELECT * FROM projects WHERE project_id = ?", (project_id,)
            ).fetchone()
        )
        created.update(_project_aggregates(conn, project_id))

    return created


# ---------------------------------------------------------------------------
# PUT /api/projects/{project_id}
# ---------------------------------------------------------------------------

@router.put("/{project_id}", summary="Update an existing project")
def update_project(project_id: str, body: ProjectUpdate):
    """Update supplied fields; unset fields are left unchanged."""
    updates = {k: v for k, v in body.model_dump().items() if v is not None}
    if not updates:
        raise HTTPException(status_code=400, detail="No fields provided to update")

    # Stringify date values
    for key in ("start_date", "expected_completion_date"):
        if key in updates:
            updates[key] = updates[key].isoformat()

    updates["updated_at"] = datetime.now(timezone.utc).isoformat(sep=" ", timespec="seconds")

    set_clause = ", ".join(f"{col} = ?" for col in updates)
    values = list(updates.values()) + [project_id]

    with get_connection() as conn:
        cur = conn.execute(
            f"UPDATE projects SET {set_clause} WHERE project_id = ?", values
        )
        conn.commit()
        if cur.rowcount == 0:
            raise HTTPException(status_code=404, detail=f"Project '{project_id}' not found")

        updated = _row_to_dict(
            conn.execute(
                "SELECT * FROM projects WHERE project_id = ?", (project_id,)
            ).fetchone()
        )
        updated.update(_project_aggregates(conn, project_id))

    return updated


# ---------------------------------------------------------------------------
# DELETE /api/projects/{project_id}
# ---------------------------------------------------------------------------

@router.delete("/{project_id}", status_code=200, summary="Delete a project (Admin only)")
def delete_project(project_id: str, _admin=Depends(require_admin)):
    """Delete project; cascades to risks, mitigations, and history via FK."""
    with get_connection() as conn:
        cur = conn.execute(
            "DELETE FROM projects WHERE project_id = ?", (project_id,)
        )
        conn.commit()
        if cur.rowcount == 0:
            raise HTTPException(status_code=404, detail=f"Project '{project_id}' not found")

    return {"detail": f"Project '{project_id}' deleted successfully"}
