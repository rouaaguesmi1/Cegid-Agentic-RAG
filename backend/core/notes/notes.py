"""
Notes persistence — SQLite database-backed note storage and CRUD operations.
Supports full isolation by user_id and clean auto-correct features.
"""
from __future__ import annotations

import logging
import re
import uuid
from datetime import UTC, datetime
from typing import Optional

from infra.db import db

_logger = logging.getLogger(__name__)


def get_all(user_id: str) -> list[dict]:
    """Retrieve all notes belonging to the specified user from SQLite."""
    with db._get_connection() as conn:
        cur = conn.execute(
            "SELECT * FROM notes WHERE user_id = ? ORDER BY updated_at DESC",
            (user_id,),
        )
        return [dict(r) for r in cur.fetchall()]


def create(title: str, content: str, user_id: str, chat_id: str | None = None) -> dict:
    """Create a new note in the SQLite database associated with the user."""
    note_id = str(uuid.uuid4())
    now = datetime.now(UTC).isoformat()
    note_title = title.strip() or "Untitled Note"
    note_content = content.strip()

    with db._get_connection() as conn:
        conn.execute(
            """
            INSERT INTO notes (id, user_id, chat_id, title, content, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                note_id,
                user_id,
                chat_id,
                note_title,
                note_content,
                now,
                now,
            ),
        )
        conn.commit()

    db.log_audit(user_id, "create_note", f"Note created: '{note_title}' (ID: {note_id})")

    return {
        "id": note_id,
        "user_id": user_id,
        "chat_id": chat_id,
        "title": note_title,
        "content": note_content,
        "created_at": now,
        "updated_at": now,
    }


def update(note_id: str, title: str = None, content: str = None,
           user_id: str = "") -> Optional[dict]:
    """Update a specific note's title and content in SQLite, isolated by user_id."""
    now = datetime.now(UTC).isoformat()

    with db._get_connection() as conn:
        # Check ownership
        cur = conn.execute("SELECT id FROM notes WHERE id = ? AND user_id = ?", (note_id, user_id))
        if not cur.fetchone():
            return None

        if title is not None:
            conn.execute("UPDATE notes SET title = ? WHERE id = ?", (title.strip(), note_id))
        if content is not None:
            conn.execute("UPDATE notes SET content = ? WHERE id = ?", (content.strip(), note_id))

        conn.execute("UPDATE notes SET updated_at = ? WHERE id = ?", (now, note_id))
        conn.commit()

        # Fetch and return updated note
        cur = conn.execute("SELECT * FROM notes WHERE id = ?", (note_id,))
        updated_note = dict(cur.fetchone())

    db.log_audit(user_id, "update_note", f"Note updated: '{updated_note['title']}' (ID: {note_id})")
    return updated_note


def delete(note_id: str, user_id: str) -> bool:
    """Delete a note from SQLite, isolated by user_id."""
    with db._get_connection() as conn:
        cur = conn.execute("SELECT title FROM notes WHERE id = ? AND user_id = ?", (note_id, user_id))
        row = cur.fetchone()
        if not row:
            return False

        note_title = row["title"]
        conn.execute("DELETE FROM notes WHERE id = ? AND user_id = ?", (note_id, user_id))
        conn.commit()

    db.log_audit(user_id, "delete_note", f"Note deleted: '{note_title}' (ID: {note_id})")
    return True


def auto_correct(content: str) -> str:
    """
    Basic auto-correct: fix spacing issues and capitalize the first letter.
    """
    content = re.sub(r' +', ' ', content)
    content = re.sub(r' ([.,;:!?])', r'\1', content)
    if content:
        content = content[0].upper() + content[1:]
    return content.strip()
