"""
app/auth.py
-----------
Security utilities for PRMAMS:
  - PBKDF2-SHA256 password hashing with random salt (stdlib only)
  - HMAC-SHA256 signed Bearer tokens (no fragile C extensions)
  - FastAPI dependency helpers: get_current_user, require_admin
"""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import time
from typing import Optional

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------

# Token secret – in production load from an env variable
_SECRET = os.environ.get("PRMAMS_SECRET", "prmams-dev-secret-change-in-production")
_TOKEN_TTL_SECONDS = 60 * 60 * 8   # 8 hours

# ---------------------------------------------------------------------------
# Password hashing
# ---------------------------------------------------------------------------

def hash_password(password: str) -> str:
    """Return a string of the form ``<hex-salt>$<hex-hash>``."""
    salt = os.urandom(16)
    dk   = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, 260_000)
    return salt.hex() + "$" + dk.hex()


def verify_password(password: str, stored: str) -> bool:
    """Compare *password* against a stored hash string.  Constant-time."""
    try:
        salt_hex, hash_hex = stored.split("$", 1)
        salt = bytes.fromhex(salt_hex)
        expected = bytes.fromhex(hash_hex)
    except (ValueError, TypeError):
        return False
    dk = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, 260_000)
    return hmac.compare_digest(dk, expected)


# ---------------------------------------------------------------------------
# Token issuance / verification
# ---------------------------------------------------------------------------

def _sign(payload: str) -> str:
    return hmac.new(_SECRET.encode(), payload.encode(), "sha256").hexdigest()


def create_token(user_id: int, username: str, role: str) -> str:
    """Return a signed bearer token that encodes user identity and expiry."""
    payload = json.dumps(
        {"uid": user_id, "sub": username, "role": role, "exp": time.time() + _TOKEN_TTL_SECONDS},
        separators=(",", ":"),
    )
    import base64
    b64 = base64.urlsafe_b64encode(payload.encode()).decode()
    sig  = _sign(b64)
    return f"{b64}.{sig}"


def decode_token(token: str) -> Optional[dict]:
    """Verify and decode a bearer token.  Returns the payload dict or None."""
    import base64
    try:
        b64, sig = token.rsplit(".", 1)
    except ValueError:
        return None
    if not hmac.compare_digest(_sign(b64), sig):
        return None
    try:
        payload = json.loads(base64.urlsafe_b64decode(b64 + "==").decode())
    except Exception:
        return None
    if payload.get("exp", 0) < time.time():
        return None
    return payload


# ---------------------------------------------------------------------------
# FastAPI dependencies
# ---------------------------------------------------------------------------

_bearer = HTTPBearer(auto_error=False)


def get_current_user(
    creds: Optional[HTTPAuthorizationCredentials] = Depends(_bearer),
) -> dict:
    """Require a valid Bearer token; return the decoded payload."""
    if creds is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required",
            headers={"WWW-Authenticate": "Bearer"},
        )
    payload = decode_token(creds.credentials)
    if payload is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired token",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return payload


def require_admin(current_user: dict = Depends(get_current_user)) -> dict:
    """Require Admin role; raises 403 for non-admin authenticated users."""
    if current_user.get("role") != "admin":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Admin access required",
        )
    return current_user
