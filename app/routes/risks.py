"""
app/routes/risks.py
-------------------
CRUD endpoints for the /api/risks resource.

Scoring (risk_score, severity) is always recomputed from probability and impact
using the shared helpers in app.db.database.  Every create or score-changing
update appends a row to risk_history automatically.
"""

from __future__ import annotations

from datetime import date, datetime, timezone
from typing import Optional

from fastapi import APIRouter, HTTPException, Query

from app.db.database import compute_risk_score, compute_severity, get_connection
from app.schemas import RiskCreate, RiskUpdate

router = APIRouter(prefix="/api/risks", tags=["risks"])


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------

def _next_risk_id(conn) -> str:
    """Generate the next sequential risk_id (e.g. RSK-241)."""
    row = conn.execute(
        "SELECT risk_id FROM risks ORDER BY risk_id DESC LIMIT 1"
    ).fetchone()
    if row is None:
        return "RSK-001"
    last_num = int(row["risk_id"].split("-")[1])
    return f"RSK-{last_num + 1:03d}"


def _record_history(conn, risk_id: str, change_note: str = "") -> None:
    """Append the current risk state to risk_history."""
    row = conn.execute("SELECT * FROM risks WHERE risk_id = ?", (risk_id,)).fetchone()
    if row is None:
        return
    conn.execute(
        """
        INSERT INTO risk_history
            (risk_id, recorded_date, probability, impact,
             risk_score, severity, status, change_note)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            risk_id,
            date.today().isoformat(),
            row["probability"],
            row["impact"],
            row["risk_score"],
            row["severity"],
            row["status"],
            change_note,
        ),
    )


def _row_to_dict(row) -> dict:
    return dict(row)


# ---------------------------------------------------------------------------
# GET /api/risks
# ---------------------------------------------------------------------------

@router.get("/", summary="List and search risks")
def list_risks(
    search:     Optional[str] = Query(None, description="Search id, title, description, owner"),
    project_id: Optional[str] = Query(None),
    category:   Optional[str] = Query(None),
    severity:   Optional[str] = Query(None),
    status:     Optional[str] = Query(None),
    sort_by:    str           = Query("risk_id"),
    sort_dir:   str           = Query("asc", pattern="^(asc|desc)$"),
):
    """Return all risks with optional filters, joined with project_name and department."""
    allowed_sort = {
        "risk_id", "title", "category", "severity", "status",
        "risk_score", "probability", "impact", "project_id",
    }
    if sort_by not in allowed_sort:
        sort_by = "risk_id"

    sql = """
        SELECT r.*, p.project_name, p.department
        FROM risks r
        JOIN projects p ON r.project_id = p.project_id
        WHERE 1=1
    """
    params: list = []

    if search:
        sql += (
            " AND (r.risk_id LIKE ? OR r.title LIKE ?"
            " OR r.description LIKE ? OR r.risk_owner LIKE ?)"
        )
        like = f"%{search}%"
        params.extend([like, like, like, like])

    if project_id:
        sql += " AND r.project_id = ?"
        params.append(project_id)
    if category:
        sql += " AND r.category = ?"
        params.append(category)
    if severity:
        sql += " AND r.severity = ?"
        params.append(severity)
    if status:
        sql += " AND r.status = ?"
        params.append(status)

    sql += f" ORDER BY r.{sort_by} {sort_dir.upper()}"

    with get_connection() as conn:
        rows = conn.execute(sql, params).fetchall()

    return [_row_to_dict(r) for r in rows]


# ---------------------------------------------------------------------------
# GET /api/risks/{risk_id}
# ---------------------------------------------------------------------------

@router.get("/{risk_id}", summary="Get risk details with mitigations and history")
def get_risk(risk_id: str):
    """Return risk details, project info, linked mitigations, and history."""
    with get_connection() as conn:
        row = conn.execute(
            """
            SELECT r.*, p.project_name, p.department
            FROM risks r
            JOIN projects p ON r.project_id = p.project_id
            WHERE r.risk_id = ?
            """,
            (risk_id,),
        ).fetchone()
        if row is None:
            raise HTTPException(status_code=404, detail=f"Risk '{risk_id}' not found")

        risk = _row_to_dict(row)

        mitigations = conn.execute(
            "SELECT * FROM mitigations WHERE risk_id = ? ORDER BY deadline",
            (risk_id,),
        ).fetchall()
        risk["mitigations"] = [_row_to_dict(m) for m in mitigations]

        history = conn.execute(
            "SELECT * FROM risk_history WHERE risk_id = ? ORDER BY recorded_date",
            (risk_id,),
        ).fetchall()
        risk["history"] = [_row_to_dict(h) for h in history]

    return risk


# ---------------------------------------------------------------------------
# POST /api/risks
# ---------------------------------------------------------------------------

@router.post("/", status_code=201, summary="Create a new risk")
def create_risk(body: RiskCreate):
    """Validate project exists, auto-generate risk_id, compute score/severity, log history."""
    with get_connection() as conn:
        proj = conn.execute(
            "SELECT project_id FROM projects WHERE project_id = ?", (body.project_id,)
        ).fetchone()
        if proj is None:
            raise HTTPException(
                status_code=404,
                detail=f"Project '{body.project_id}' not found",
            )

        risk_id    = _next_risk_id(conn)
        risk_score = compute_risk_score(body.probability, body.impact)
        severity   = compute_severity(risk_score)
        now        = datetime.now(timezone.utc).isoformat(sep=" ", timespec="seconds")

        conn.execute(
            """
            INSERT INTO risks (
                risk_id, project_id, title, description, category,
                probability, impact, risk_score, severity,
                risk_owner, identification_date, expected_occurrence_date,
                status, mitigation_strategy, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                risk_id,
                body.project_id,
                body.title,
                body.description,
                body.category,
                body.probability,
                body.impact,
                risk_score,
                severity,
                body.risk_owner,
                body.identification_date.isoformat(),
                body.expected_occurrence_date.isoformat()
                if body.expected_occurrence_date else None,
                body.status,
                body.mitigation_strategy,
                now,
                now,
            ),
        )
        _record_history(conn, risk_id, change_note="Initial creation")
        conn.commit()

        created = _row_to_dict(
            conn.execute("SELECT * FROM risks WHERE risk_id = ?", (risk_id,)).fetchone()
        )

    return created


# ---------------------------------------------------------------------------
# PUT /api/risks/{risk_id}
# ---------------------------------------------------------------------------

@router.put("/{risk_id}", summary="Update an existing risk")
def update_risk(risk_id: str, body: RiskUpdate):
    """Update fields; recompute score/severity if probability or impact changed; log history."""
    with get_connection() as conn:
        existing = conn.execute(
            "SELECT * FROM risks WHERE risk_id = ?", (risk_id,)
        ).fetchone()
        if existing is None:
            raise HTTPException(status_code=404, detail=f"Risk '{risk_id}' not found")

        updates = {k: v for k, v in body.model_dump().items() if v is not None}
        if not updates:
            raise HTTPException(status_code=400, detail="No fields provided to update")

        # Determine new probability / impact (fall back to existing values)
        new_prob   = updates.get("probability", existing["probability"])
        new_impact = updates.get("impact",      existing["impact"])
        new_score  = compute_risk_score(new_prob, new_impact)
        new_sev    = compute_severity(new_score)
        updates["risk_score"] = new_score
        updates["severity"]   = new_sev

        # Stringify date values
        for key in ("identification_date", "expected_occurrence_date"):
            if key in updates and updates[key] is not None:
                updates[key] = updates[key].isoformat()

        updates["updated_at"] = datetime.now(timezone.utc).isoformat(sep=" ", timespec="seconds")

        set_clause = ", ".join(f"{col} = ?" for col in updates)
        values     = list(updates.values()) + [risk_id]
        conn.execute(f"UPDATE risks SET {set_clause} WHERE risk_id = ?", values)

        # Log history when score or status changes
        new_status = updates.get("status", existing["status"])
        score_changed  = new_score  != existing["risk_score"]
        status_changed = new_status != existing["status"]
        if score_changed or status_changed:
            _record_history(
                conn,
                risk_id,
                change_note="Score updated" if score_changed else "Status updated",
            )

        conn.commit()
        updated = _row_to_dict(
            conn.execute("SELECT * FROM risks WHERE risk_id = ?", (risk_id,)).fetchone()
        )

    return updated


# ---------------------------------------------------------------------------
# DELETE /api/risks/{risk_id}
# ---------------------------------------------------------------------------

@router.delete("/{risk_id}", status_code=200, summary="Delete a risk")
def delete_risk(risk_id: str):
    """Delete risk; cascades to mitigations and history via FK."""
    with get_connection() as conn:
        cur = conn.execute("DELETE FROM risks WHERE risk_id = ?", (risk_id,))
        conn.commit()
        if cur.rowcount == 0:
            raise HTTPException(status_code=404, detail=f"Risk '{risk_id}' not found")

    return {"detail": f"Risk '{risk_id}' deleted successfully"}
