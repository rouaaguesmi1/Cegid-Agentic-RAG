"""Password hashing: bcrypt, with one-time verification of legacy SHA-256 hashes."""
from __future__ import annotations

import base64
import hashlib
import hmac
import re

import bcrypt

MIN_PASSWORD_LENGTH = 8
_LEGACY = re.compile(r"[0-9a-f]{64}")


def _prepare(password: str) -> bytes:
    # bcrypt only reads 72 bytes. Pre-hashing keeps long passwords fully significant.
    return base64.b64encode(hashlib.sha256(password.encode("utf-8")).digest())


def hash_password(password: str) -> str:
    return bcrypt.hashpw(_prepare(password), bcrypt.gensalt()).decode("ascii")


def verify_password(password: str, stored: str) -> tuple[bool, bool]:
    """Return (matches, needs_upgrade)."""
    if _LEGACY.fullmatch(stored):
        digest = hashlib.sha256(password.encode("utf-8")).hexdigest()
        return hmac.compare_digest(digest, stored), True
    if not stored.startswith("$2"):     # placeholder accounts cannot log in
        return False, False
    try:
        return bcrypt.checkpw(_prepare(password), stored.encode("ascii")), False
    except ValueError:
        return False, False


# Checked when the account does not exist, so response time does not reveal it.
DUMMY_HASH = hash_password("no-such-account")
