"""
api/auth.py — authorisation for destructive operations.

One shared secret, held only by the backend (``CODEAUTOPSY_ADMIN_TOKEN``) and sent as ``Authorization: Bearer <token>``.
It fails closed: with no token configured, or one too short to be a secret, the operation is refused for everyone.
This is not a user system.  The frontend must never be given this token.
"""

from __future__ import annotations

import hmac
import os
from typing import Optional

from fastapi import Header, HTTPException

TOKEN_VARIABLE = "CODEAUTOPSY_ADMIN_TOKEN"
MIN_TOKEN_LENGTH = 16


def require_admin(authorization: Optional[str] = Header(default=None)) -> None:
    token = os.getenv(TOKEN_VARIABLE, "")
    if len(token) < MIN_TOKEN_LENGTH:
        raise HTTPException(403, f"This operation is disabled. Set {TOKEN_VARIABLE} (at least {MIN_TOKEN_LENGTH} characters) on the backend to enable it.")
    scheme, _, supplied = (authorization or "").partition(" ")
    if scheme.lower() != "bearer" or not hmac.compare_digest(supplied.encode(), token.encode()):
        raise HTTPException(401, "A valid admin token is required.", headers={"WWW-Authenticate": "Bearer"})
