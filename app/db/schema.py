"""
app/db/schema.py
----------------
DDL helpers that create all PRMAMS tables inside the SQLite database.
Call ``create_all_tables()`` once at startup or during seeding.
"""

from app.db.database import get_connection

# ---------------------------------------------------------------------------
# Individual table creators
# ---------------------------------------------------------------------------

_SQL_DATASET_METADATA = """
CREATE TABLE IF NOT EXISTS dataset_metadata (
    id               INTEGER PRIMARY KEY AUTOINCREMENT,
    source_type      TEXT    NOT NULL CHECK (source_type IN ('synthetic', 'uploaded')),
    label            TEXT    NOT NULL,
    seed             INTEGER,
    created_at       DATETIME DEFAULT (datetime('now')),
    record_counts_json TEXT
);
"""

_SQL_PROJECTS = """
CREATE TABLE IF NOT EXISTS projects (
    project_id               TEXT PRIMARY KEY,   -- e.g. PRJ-001
    project_name             TEXT NOT NULL,
    description              TEXT,
    department               TEXT NOT NULL,
    project_manager          TEXT NOT NULL,
    start_date               DATE NOT NULL,
    expected_completion_date DATE NOT NULL,
    budget                   REAL NOT NULL,
    status                   TEXT NOT NULL CHECK (status IN (
                                 'Planning', 'Active', 'On Hold', 'Completed', 'At Risk')),
    priority                 TEXT NOT NULL CHECK (priority IN (
                                 'Low', 'Medium', 'High', 'Critical')),
    created_at               DATETIME DEFAULT (datetime('now')),
    updated_at               DATETIME DEFAULT (datetime('now'))
);
"""

_SQL_RISKS = """
CREATE TABLE IF NOT EXISTS risks (
    risk_id                 TEXT PRIMARY KEY,   -- e.g. RSK-001
    project_id              TEXT NOT NULL REFERENCES projects(project_id) ON DELETE CASCADE,
    title                   TEXT NOT NULL,
    description             TEXT,
    category                TEXT NOT NULL CHECK (category IN (
                                'Financial', 'Technical', 'Operational', 'Resource',
                                'Schedule', 'Security', 'Environmental', 'Compliance')),
    probability             INTEGER NOT NULL CHECK (probability BETWEEN 1 AND 5),
    impact                  INTEGER NOT NULL CHECK (impact BETWEEN 1 AND 5),
    risk_score              INTEGER NOT NULL,
    severity                TEXT    NOT NULL CHECK (severity IN (
                                'Low', 'Medium', 'High', 'Critical')),
    risk_owner              TEXT    NOT NULL,
    identification_date     DATE    NOT NULL,
    expected_occurrence_date DATE,
    status                  TEXT    NOT NULL CHECK (status IN (
                                'Open', 'Monitoring', 'Mitigated', 'Closed', 'Escalated')),
    mitigation_strategy     TEXT,
    created_at              DATETIME DEFAULT (datetime('now')),
    updated_at              DATETIME DEFAULT (datetime('now'))
);
"""

_SQL_MITIGATIONS = """
CREATE TABLE IF NOT EXISTS mitigations (
    mitigation_id        TEXT PRIMARY KEY,  -- e.g. MIT-001
    risk_id              TEXT NOT NULL REFERENCES risks(risk_id) ON DELETE CASCADE,
    action_title         TEXT NOT NULL,
    assigned_to          TEXT NOT NULL,
    deadline             DATE NOT NULL,
    progress             INTEGER NOT NULL DEFAULT 0 CHECK (progress BETWEEN 0 AND 100),
    status               TEXT NOT NULL CHECK (status IN (
                             'Pending', 'In Progress', 'Completed', 'Overdue')),
    effectiveness_score  INTEGER NOT NULL DEFAULT 0 CHECK (effectiveness_score BETWEEN 0 AND 100),
    residual_probability INTEGER NOT NULL CHECK (residual_probability BETWEEN 1 AND 5),
    residual_impact      INTEGER NOT NULL CHECK (residual_impact BETWEEN 1 AND 5),
    residual_risk_score  INTEGER NOT NULL,
    notes                TEXT,
    created_at           DATETIME DEFAULT (datetime('now')),
    updated_at           DATETIME DEFAULT (datetime('now'))
);
"""

_SQL_RISK_HISTORY = """
CREATE TABLE IF NOT EXISTS risk_history (
    history_id    INTEGER PRIMARY KEY AUTOINCREMENT,
    risk_id       TEXT    NOT NULL REFERENCES risks(risk_id) ON DELETE CASCADE,
    recorded_date DATE    NOT NULL,
    probability   INTEGER NOT NULL,
    impact        INTEGER NOT NULL,
    risk_score    INTEGER NOT NULL,
    severity      TEXT    NOT NULL,
    status        TEXT    NOT NULL,
    change_note   TEXT
);
"""

_SQL_USERS = """
CREATE TABLE IF NOT EXISTS users (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    username      TEXT    NOT NULL UNIQUE,
    full_name     TEXT    NOT NULL,
    email         TEXT    NOT NULL DEFAULT '',
    password_hash TEXT    NOT NULL,
    role          TEXT    NOT NULL DEFAULT 'user' CHECK (role IN ('admin', 'user')),
    created_at    DATETIME DEFAULT (datetime('now'))
);
"""

# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def create_all_tables() -> None:
    """Create all PRMAMS tables if they do not already exist."""
    ddl_statements = [
        _SQL_DATASET_METADATA,
        _SQL_PROJECTS,
        _SQL_RISKS,
        _SQL_MITIGATIONS,
        _SQL_RISK_HISTORY,
        _SQL_USERS,
    ]
    with get_connection() as conn:
        for ddl in ddl_statements:
            conn.execute(ddl)
        conn.commit()
