"""
Login sessions.

Tokens are opaque random strings. Only their SHA-256 hash is stored, so a copy
of the database cannot be used to log in.
"""
from __future__ import annotations

import hashlib
import secrets
import time
from typing import Optional

import config
from infra.db import db


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def create_session(user_id: str) -> str:
    token = secrets.token_urlsafe(32)
    now = int(time.time())
    with db._get_connection() as conn:
        conn.execute("DELETE FROM sessions WHERE expires_at <= ?", (now,))
        conn.execute(
            "INSERT INTO sessions (token_hash, user_id, created_at, expires_at) VALUES (?, ?, ?, ?)",
            (_hash(token), user_id, now, now + config.SESSION_TTL_HOURS * 3600),
        )
    return token


def resolve_session(token: str) -> Optional[str]:
    """Return the user id behind a live token, or None."""
    if not token:
        return None
    with db._get_connection() as conn:
        row = conn.execute(
            "SELECT user_id FROM sessions WHERE token_hash = ? AND expires_at > ?",
            (_hash(token), int(time.time())),
        ).fetchone()
    return row["user_id"] if row else None


def revoke_session(token: str) -> None:
    with db._get_connection() as conn:
        conn.execute("DELETE FROM sessions WHERE token_hash = ?", (_hash(token),))


def revoke_other_sessions(user_id: str, keep_token: str) -> None:
    with db._get_connection() as conn:
        conn.execute(
            "DELETE FROM sessions WHERE user_id = ? AND token_hash != ?",
            (user_id, _hash(keep_token)),
        )


def count_active_sessions() -> int:
    with db._get_connection() as conn:
        return conn.execute(
            "SELECT COUNT(*) AS n FROM sessions WHERE expires_at > ?", (int(time.time()),)
        ).fetchone()["n"]
