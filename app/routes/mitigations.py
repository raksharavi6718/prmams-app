"""
app/routes/mitigations.py
-------------------------
CRUD endpoints for the /api/mitigations resource.

Residual probability / impact are derived from the parent risk's values and
the effectiveness_score (0–100).  residual_risk_score is always recomputed
from residual_probability * residual_impact.
"""

from __future__ import annotations

import math
from datetime import date, datetime, timezone
from typing import Optional

from fastapi import APIRouter, HTTPException, Query

from app.db.database import compute_risk_score, get_connection
from app.schemas import MitigationCreate, MitigationUpdate

router = APIRouter(prefix="/api/mitigations", tags=["mitigations"])


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------

def _next_mitigation_id(conn) -> str:
    """Generate the next sequential mitigation_id (e.g. MIT-131)."""
    row = conn.execute(
        "SELECT mitigation_id FROM mitigations ORDER BY mitigation_id DESC LIMIT 1"
    ).fetchone()
    if row is None:
        return "MIT-001"
    last_num = int(row["mitigation_id"].split("-")[1])
    return f"MIT-{last_num + 1:03d}"


def _compute_residuals(
    probability: int, impact: int, effectiveness_score: int
) -> tuple[int, int, int]:
    """Derive residual_probability, residual_impact, residual_risk_score.

    Effectiveness (0-100) reduces both probability and impact proportionally.
    Results are clamped to the [1, 5] range.
    """
    reduction = effectiveness_score / 100.0
    res_prob   = max(1, math.ceil(probability   * (1 - reduction)))
    res_impact = max(1, math.ceil(impact         * (1 - reduction)))
    res_score  = compute_risk_score(res_prob, res_impact)
    return res_prob, res_impact, res_score


def _row_to_dict(row) -> dict:
    return dict(row)


# ---------------------------------------------------------------------------
# GET /api/mitigations
# ---------------------------------------------------------------------------

@router.get("/", summary="List and search mitigations")
def list_mitigations(
    search:     Optional[str] = Query(None, description="Search id, action_title, assigned_to"),
    risk_id:    Optional[str] = Query(None),
    project_id: Optional[str] = Query(None),
    status:     Optional[str] = Query(None),
    sort_by:    str           = Query("mitigation_id"),
    sort_dir:   str           = Query("asc", pattern="^(asc|desc)$"),
):
    """Return mitigations joined with risk title and project info."""
    allowed_sort = {
        "mitigation_id", "action_title", "deadline", "status",
        "progress", "effectiveness_score", "residual_risk_score",
    }
    if sort_by not in allowed_sort:
        sort_by = "mitigation_id"

    sql = """
        SELECT m.*,
               r.title          AS risk_title,
               r.risk_score     AS original_risk_score,
               r.severity       AS original_severity,
               r.project_id     AS project_id,
               p.project_name   AS project_name
        FROM mitigations m
        JOIN risks    r ON m.risk_id    = r.risk_id
        JOIN projects p ON r.project_id = p.project_id
        WHERE 1=1
    """
    params: list = []

    if search:
        sql += (
            " AND (m.mitigation_id LIKE ? OR m.action_title LIKE ?"
            " OR m.assigned_to LIKE ?)"
        )
        like = f"%{search}%"
        params.extend([like, like, like])

    if risk_id:
        sql += " AND m.risk_id = ?"
        params.append(risk_id)
    if project_id:
        sql += " AND r.project_id = ?"
        params.append(project_id)
    if status:
        sql += " AND m.status = ?"
        params.append(status)

    sql += f" ORDER BY m.{sort_by} {sort_dir.upper()}"

    with get_connection() as conn:
        rows = conn.execute(sql, params).fetchall()

    return [_row_to_dict(r) for r in rows]


# ---------------------------------------------------------------------------
# GET /api/mitigations/{mitigation_id}
# ---------------------------------------------------------------------------

@router.get("/{mitigation_id}", summary="Get mitigation details")
def get_mitigation(mitigation_id: str):
    """Return mitigation with its linked risk and project info."""
    with get_connection() as conn:
        row = conn.execute(
            """
            SELECT m.*,
                   r.title        AS risk_title,
                   r.risk_score   AS original_risk_score,
                   r.severity     AS original_severity,
                   r.project_id   AS project_id,
                   p.project_name AS project_name
            FROM mitigations m
            JOIN risks    r ON m.risk_id    = r.risk_id
            JOIN projects p ON r.project_id = p.project_id
            WHERE m.mitigation_id = ?
            """,
            (mitigation_id,),
        ).fetchone()
        if row is None:
            raise HTTPException(
                status_code=404, detail=f"Mitigation '{mitigation_id}' not found"
            )
    return _row_to_dict(row)


# ---------------------------------------------------------------------------
# POST /api/mitigations
# ---------------------------------------------------------------------------

@router.post("/", status_code=201, summary="Create a new mitigation")
def create_mitigation(body: MitigationCreate):
    """Validate risk exists, auto-generate mitigation_id, compute residuals."""
    with get_connection() as conn:
        risk = conn.execute(
            "SELECT * FROM risks WHERE risk_id = ?", (body.risk_id,)
        ).fetchone()
        if risk is None:
            raise HTTPException(
                status_code=404, detail=f"Risk '{body.risk_id}' not found"
            )

        mitigation_id = _next_mitigation_id(conn)
        res_prob, res_impact, res_score = _compute_residuals(
            risk["probability"], risk["impact"], body.effectiveness_score
        )

        # Auto-detect Overdue
        status = body.status
        if status != "Completed" and body.deadline < date.today():
            status = "Overdue"

        now = datetime.now(timezone.utc).isoformat(sep=" ", timespec="seconds")

        conn.execute(
            """
            INSERT INTO mitigations (
                mitigation_id, risk_id, action_title, assigned_to, deadline,
                progress, status, effectiveness_score,
                residual_probability, residual_impact, residual_risk_score,
                notes, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                mitigation_id,
                body.risk_id,
                body.action_title,
                body.assigned_to,
                body.deadline.isoformat(),
                body.progress,
                status,
                body.effectiveness_score,
                res_prob,
                res_impact,
                res_score,
                body.notes,
                now,
                now,
            ),
        )
        conn.commit()

        created = _row_to_dict(
            conn.execute(
                "SELECT * FROM mitigations WHERE mitigation_id = ?", (mitigation_id,)
            ).fetchone()
        )

    return created


# ---------------------------------------------------------------------------
# PUT /api/mitigations/{mitigation_id}
# ---------------------------------------------------------------------------

@router.put("/{mitigation_id}", summary="Update an existing mitigation")
def update_mitigation(mitigation_id: str, body: MitigationUpdate):
    """Update fields; recalculate residuals if effectiveness_score changes."""
    with get_connection() as conn:
        existing = conn.execute(
            "SELECT * FROM mitigations WHERE mitigation_id = ?", (mitigation_id,)
        ).fetchone()
        if existing is None:
            raise HTTPException(
                status_code=404, detail=f"Mitigation '{mitigation_id}' not found"
            )

        updates = {k: v for k, v in body.model_dump().items() if v is not None}
        if not updates:
            raise HTTPException(status_code=400, detail="No fields provided to update")

        # Recalculate residuals if effectiveness_score is being updated
        if "effectiveness_score" in updates:
            risk = conn.execute(
                "SELECT probability, impact FROM risks WHERE risk_id = ?",
                (existing["risk_id"],),
            ).fetchone()
            res_prob, res_impact, res_score = _compute_residuals(
                risk["probability"], risk["impact"], updates["effectiveness_score"]
            )
            updates["residual_probability"] = res_prob
            updates["residual_impact"]      = res_impact
            updates["residual_risk_score"]  = res_score

        # Stringify date
        if "deadline" in updates and updates["deadline"] is not None:
            updates["deadline"] = updates["deadline"].isoformat()

        # Auto-detect Overdue
        new_deadline = updates.get("deadline") or existing["deadline"]
        new_status   = updates.get("status")   or existing["status"]
        if new_status != "Completed":
            deadline_date = (
                date.fromisoformat(new_deadline)
                if isinstance(new_deadline, str) else new_deadline
            )
            if deadline_date < date.today():
                updates["status"] = "Overdue"

        updates["updated_at"] = datetime.now(timezone.utc).isoformat(sep=" ", timespec="seconds")

        set_clause = ", ".join(f"{col} = ?" for col in updates)
        values     = list(updates.values()) + [mitigation_id]
        conn.execute(
            f"UPDATE mitigations SET {set_clause} WHERE mitigation_id = ?", values
        )
        conn.commit()

        updated = _row_to_dict(
            conn.execute(
                "SELECT * FROM mitigations WHERE mitigation_id = ?", (mitigation_id,)
            ).fetchone()
        )

    return updated


# ---------------------------------------------------------------------------
# DELETE /api/mitigations/{mitigation_id}
# ---------------------------------------------------------------------------

@router.delete("/{mitigation_id}", status_code=200, summary="Delete a mitigation")
def delete_mitigation(mitigation_id: str):
    """Delete mitigation cleanly."""
    with get_connection() as conn:
        cur = conn.execute(
            "DELETE FROM mitigations WHERE mitigation_id = ?", (mitigation_id,)
        )
        conn.commit()
        if cur.rowcount == 0:
            raise HTTPException(
                status_code=404, detail=f"Mitigation '{mitigation_id}' not found"
            )

    return {"detail": f"Mitigation '{mitigation_id}' deleted successfully"}
