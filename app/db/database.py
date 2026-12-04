"""
app/db/database.py
------------------
Database connection factory and shared scoring helpers for PRMAMS.
"""

import sqlite3
from pathlib import Path

# Canonical path to the SQLite database file
DB_PATH = Path(__file__).resolve().parents[2] / "data" / "prmams.db"


def get_connection() -> sqlite3.Connection:
    """Return a SQLite connection with foreign-key enforcement enabled.

    The ``detect_types`` flag allows Python's sqlite3 module to convert
    DATE / DATETIME columns back to native Python objects automatically.
    """
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_PATH, detect_types=sqlite3.PARSE_DECLTYPES)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


# ---------------------------------------------------------------------------
# Shared scoring helpers
# ---------------------------------------------------------------------------

def compute_risk_score(probability: int, impact: int) -> int:
    """Return risk_score as probability * impact (range 1–25)."""
    return probability * impact


def compute_severity(risk_score: int) -> str:
    """Map a numeric risk_score to a severity label.

    Severity bands:
        1–4   → Low
        5–9   → Medium
        10–16 → High
        17–25 → Critical
    """
    if risk_score <= 4:
        return "Low"
    elif risk_score <= 9:
        return "Medium"
    elif risk_score <= 16:
        return "High"
    else:
        return "Critical"
