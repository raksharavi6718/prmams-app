"""
app/routes/auth.py
------------------
Authentication & user management endpoints under /api/auth.

  POST /api/auth/login     — verify credentials, return token + user object
  POST /api/auth/register  — create new account (role='user' always)
  GET  /api/auth/me        — return current authenticated user
  GET  /api/auth/users     — Admin-only: list all users (no password_hash)
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field

from app.auth import (
    create_token,
    get_current_user,
    hash_password,
    require_admin,
    verify_password,
)
from app.db.database import get_connection

router = APIRouter(prefix="/api/auth", tags=["auth"])


# ---------------------------------------------------------------------------
# Request / response schemas
# ---------------------------------------------------------------------------

class LoginRequest(BaseModel):
    username: str
    password: str


class RegisterRequest(BaseModel):
    username: str = Field(..., min_length=3, max_length=64)
    password: str = Field(..., min_length=6)
    full_name: str = Field(..., min_length=1, max_length=128)
    email: str = Field(..., min_length=3, max_length=256)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _user_row_to_dict(row) -> dict[str, Any]:
    """Convert a sqlite3.Row (users table) to a dict without password_hash."""
    d = dict(row)
    d.pop("password_hash", None)
    return d


def _get_user_by_username(username: str) -> dict | None:
    with get_connection() as conn:
        row = conn.execute(
            "SELECT * FROM users WHERE username = ?", (username,)
        ).fetchone()
    return dict(row) if row else None


def _get_user_by_id(user_id: int) -> dict | None:
    with get_connection() as conn:
        row = conn.execute(
            "SELECT * FROM users WHERE id = ?", (user_id,)
        ).fetchone()
    return dict(row) if row else None


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------

@router.post("/login", summary="Authenticate and receive a Bearer token")
def login(body: LoginRequest):
    """Verify credentials and return an access_token plus the user object."""
    user = _get_user_by_username(body.username)
    if user is None or not verify_password(body.password, user["password_hash"]):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid username or password",
        )
    token = create_token(user["id"], user["username"], user["role"])
    safe_user = {k: v for k, v in user.items() if k != "password_hash"}
    return {"access_token": token, "token_type": "bearer", "user": safe_user}


@router.post("/register", summary="Register a new user (role always 'user')", status_code=201)
def register(body: RegisterRequest):
    """Create a new user account.  Role is always set to 'user'."""
    if _get_user_by_username(body.username):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Username '{body.username}' is already taken",
        )
    pw_hash = hash_password(body.password)
    with get_connection() as conn:
        conn.execute(
            """INSERT INTO users (username, full_name, email, password_hash, role)
               VALUES (?, ?, ?, ?, 'user')""",
            (body.username, body.full_name, body.email, pw_hash),
        )
        conn.commit()
        row = conn.execute(
            "SELECT * FROM users WHERE username = ?", (body.username,)
        ).fetchone()
    return _user_row_to_dict(row)


@router.get("/me", summary="Return the authenticated user's profile")
def me(current_user: dict = Depends(get_current_user)):
    """Return the full profile of the currently authenticated user."""
    user = _get_user_by_id(current_user["uid"])
    if user is None:
        raise HTTPException(status_code=404, detail="User not found")
    return _user_row_to_dict(user)


@router.get("/users", summary="List all users (Admin only)")
def list_users(current_user: dict = Depends(require_admin)):
    """Return all user accounts without their password hashes.  Admin only."""
    with get_connection() as conn:
        rows = conn.execute(
            "SELECT id, username, full_name, email, role, created_at FROM users ORDER BY id"
        ).fetchall()
    return [dict(r) for r in rows]
