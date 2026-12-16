"""
User profile system — relational database auth + profile management.
Stores and validates user sessions using the persistent SQLite database.
"""
from __future__ import annotations

import json
import logging
import re
import time
import uuid
from datetime import UTC, datetime
from typing import Optional

import config
from core.auth.passwords import DUMMY_HASH, MIN_PASSWORD_LENGTH, hash_password, verify_password
from infra.db import db

_logger = logging.getLogger(__name__)


_USERNAME = re.compile(r"[a-z0-9][a-z0-9_.-]{2,31}")
_RESERVED = {"default", "anonymous", "system"}

# Failed logins per account, stored in SQLite so a restart does not reset them.
_MAX_FAILURES = 10
_FAILURE_WINDOW_S = 300


class TooManyAttempts(Exception):
    """Raised when an account has too many recent failed logins."""


def _check_throttle(target: str) -> None:
    with db._get_connection() as conn:
        (count,) = conn.execute(
            "SELECT COUNT(*) FROM login_failures WHERE target = ? AND ts > ?",
            (target, time.time() - _FAILURE_WINDOW_S),
        ).fetchone()
    if count >= _MAX_FAILURES:
        raise TooManyAttempts()


def _record_failure(target: str) -> None:
    now = time.time()
    with db._get_connection() as conn:
        conn.execute("INSERT INTO login_failures (target, ts) VALUES (?, ?)", (target, now))
        # Expired rows are useless: keep the table small.
        conn.execute("DELETE FROM login_failures WHERE ts <= ?", (now - _FAILURE_WINDOW_S,))


def _clear_failures(target: str) -> None:
    with db._get_connection() as conn:
        conn.execute("DELETE FROM login_failures WHERE target = ?", (target,))


def _check_new_password(password: str) -> None:
    if len(password) < MIN_PASSWORD_LENGTH:
        raise ValueError(f"Password must be at least {MIN_PASSWORD_LENGTH} characters")


def is_admin(user: dict) -> bool:
    return user["username"] in config.ADMIN_USERNAMES


def register(username: str, password: str, display_name: str = "", email: str = "") -> dict:
    """Register a new user in the SQLite database."""
    username = username.strip().lower()
    if not _USERNAME.fullmatch(username):
        raise ValueError("Username must be 3-32 characters: letters, digits, '.', '_' or '-', "
                         "starting with a letter or digit")
    if username in _RESERVED:
        raise ValueError(f"Username '{username}' is not available")
    _check_new_password(password)
    password_hash = hash_password(password)
    email = email.strip().lower() or f"{username}@local.system"

    # Check database connection and duplicate username/email
    with db._get_connection() as conn:
        # Check duplicate username
        cur = conn.execute("SELECT id FROM users WHERE username = ?", (username,))
        if cur.fetchone():
            raise ValueError(f"Username '{username}' already exists")

        # Check duplicate email
        cur = conn.execute("SELECT id FROM users WHERE email = ?", (email,))
        if cur.fetchone():
            raise ValueError(f"Email '{email}' already exists")

        user_id = str(uuid.uuid4())
        now = datetime.now(UTC).isoformat()
        default_pref = json.dumps({
            "language": "en",
            "mode": "auto",
            "theme": "light",
        })

        conn.execute(
            """
            INSERT INTO users (id, username, email, display_name, password_hash, avatar, preferences, created_at, last_login)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                user_id,
                username,
                email,
                display_name.strip() or username,
                password_hash,
                None,
                default_pref,
                now,
                None,
            ),
        )
        conn.commit()

    db.log_audit(user_id, "user_registration", f"User registered successfully: {username}")
    return _get_public_by_id(user_id)


def login(username_or_email: str, password: str) -> Optional[dict]:
    """Validate user credentials against SQLite and record login."""
    target = username_or_email.strip().lower()
    _check_throttle(target)

    with db._get_connection() as conn:
        row = conn.execute(
            "SELECT * FROM users WHERE username = ? OR email = ?", (target, target)
        ).fetchone()

    matches, needs_upgrade = verify_password(password, row["password_hash"] if row else DUMMY_HASH)
    if not row or not matches:
        _record_failure(target)
        return None
    _clear_failures(target)

    u = dict(row)
    with db._get_connection() as conn:
        conn.execute("UPDATE users SET last_login = ? WHERE id = ?",
                     (datetime.now(UTC).isoformat(), u["id"]))
        if needs_upgrade:
            conn.execute("UPDATE users SET password_hash = ? WHERE id = ? AND password_hash = ?",
                         (hash_password(password), u["id"], u["password_hash"]))

    user_id = u["id"]
    db.log_audit(user_id, "user_login", f"User logged in: {u['username']}")
    return _get_public_by_id(user_id)


def get_user(username_or_id: str) -> Optional[dict]:
    """Retrieve public user details by either username or unique user ID."""
    target = username_or_id.strip().lower()
    with db._get_connection() as conn:
        cur = conn.execute(
            "SELECT * FROM users WHERE id = ? OR username = ? OR email = ?",
            (username_or_id, target, target),
        )
        row = cur.fetchone()
        if not row:
            return None
        return _public(dict(row))


def update_profile(username_or_id: str, display_name: str = None,
                   avatar: str = None, preferences: dict = None) -> Optional[dict]:
    """Update profile and preferences inside SQLite relational store."""
    user = get_user(username_or_id)
    if not user:
        return None
    user_id = user["id"]

    with db._get_connection() as conn:
        if display_name is not None:
            conn.execute("UPDATE users SET display_name = ? WHERE id = ?", (display_name, user_id))
        if avatar is not None:
            conn.execute("UPDATE users SET avatar = ? WHERE id = ?", (avatar, user_id))
        if preferences:
            cur = conn.execute("SELECT preferences FROM users WHERE id = ?", (user_id,))
            current_pref = json.loads(cur.fetchone()["preferences"])
            current_pref.update(preferences)
            conn.execute("UPDATE users SET preferences = ? WHERE id = ?", (json.dumps(current_pref), user_id))
        conn.commit()

    db.log_audit(user_id, "update_profile", f"User profile updated: {user['username']}")
    return _get_public_by_id(user_id)


def change_password(username_or_id: str, old_pw: str, new_pw: str) -> bool:
    """Safely update user password in SQLite database after verification."""
    user = get_user(username_or_id)
    if not user:
        return False
    user_id = user["id"]

    with db._get_connection() as conn:
        stored = conn.execute("SELECT password_hash FROM users WHERE id = ?",
                              (user_id,)).fetchone()["password_hash"]
    if not verify_password(old_pw, stored)[0]:
        return False
    _check_new_password(new_pw)
    new_hash = hash_password(new_pw)
    with db._get_connection() as conn:
        conn.execute("UPDATE users SET password_hash = ? WHERE id = ?", (new_hash, user_id))

    db.log_audit(user_id, "change_password", f"Password changed for user ID: {user_id}")
    return True


def _get_public_by_id(user_id: str) -> dict:
    with db._get_connection() as conn:
        cur = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,))
        return _public(dict(cur.fetchone()))


def _public(u: dict) -> dict:
    """Format row dictionary into public structure with preferences parsed."""
    pub = {k: v for k, v in u.items() if k != "password_hash"}
    if isinstance(pub.get("preferences"), str):
        try:
            pub["preferences"] = json.loads(pub["preferences"])
        except Exception:
            pub["preferences"] = {}
    pub["is_admin"] = is_admin(pub)
    return pub
