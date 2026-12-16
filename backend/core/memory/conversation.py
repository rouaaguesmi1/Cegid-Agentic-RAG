"""
Relational conversation memory store backed by SQLite.
Persists chat messages and sessions securely with multi-user isolation.
"""
from __future__ import annotations

import json
import logging
import uuid
from datetime import UTC, datetime
from typing import Optional

import config
from infra.db import db

_logger = logging.getLogger(__name__)


def get_or_create_chat(chat_id: str, user_id: str, title: str = "New chat") -> str:
    """
    Create the chat if it does not exist. Does not check who owns it.
    The user must exist: accounts are never created implicitly.
    """
    now = datetime.now(UTC).isoformat()
    with db._get_connection() as conn:
        if conn.execute("SELECT 1 FROM chats WHERE id = ?", (chat_id,)).fetchone():
            return chat_id
        if not conn.execute("SELECT 1 FROM users WHERE id = ?", (user_id,)).fetchone():
            raise LookupError(f"Unknown user id: {user_id!r}")
        conn.execute(
            "INSERT OR IGNORE INTO chats (id, user_id, title, created_at, updated_at) VALUES (?, ?, ?, ?, ?)",
            (chat_id, user_id, title, now, now),
        )
    return chat_id


def get_chat_owner(chat_id: str) -> Optional[str]:
    """Return the user id owning a chat, or None if the chat does not exist."""
    with db._get_connection() as conn:
        row = conn.execute("SELECT user_id FROM chats WHERE id = ?", (chat_id,)).fetchone()
    return row["user_id"] if row else None


def add_turn(
    session_id: str,
    role: str,
    content: str,
    user_id: str,
    request_id: Optional[str] = None,
    mode: Optional[str] = None,
    language: Optional[str] = None,
    latency_ms: Optional[float] = None,
    retrieval_latency_ms: Optional[float] = None,
    generation_latency_ms: Optional[float] = None,
    cached: bool = False,
    sources: Optional[list[dict]] = None,
) -> None:
    """Save a single conversation turn (user or assistant) to SQLite."""
    get_or_create_chat(session_id, user_id)

    msg_id = str(uuid.uuid4())
    now = datetime.now(UTC).isoformat()

    with db._get_connection() as conn:
        conn.execute(
            """
            INSERT INTO messages (
                id, chat_id, role, content, request_id, mode, language,
                latency_ms, retrieval_latency_ms, generation_latency_ms, cached, timestamp,
                sources
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                msg_id,
                session_id,
                role,
                content,
                request_id,
                mode,
                language,
                latency_ms,
                retrieval_latency_ms,
                generation_latency_ms,
                1 if cached else 0,
                now,
                json.dumps(sources, ensure_ascii=False) if sources else None,
            ),
        )
        conn.execute("UPDATE chats SET updated_at = ? WHERE id = ?", (now, session_id))
        if role == "user":
            # A new chat is named after its first question, as the sidebar shows it.
            conn.execute("UPDATE chats SET title = ? WHERE id = ? AND title = ?",
                         (chat_title(content), session_id, DEFAULT_TITLE))
        conn.commit()


DEFAULT_TITLE = "New chat"
_TITLE_CHARS = 42


def chat_title(question: str) -> str:
    text = " ".join(question.split())
    return text if len(text) <= _TITLE_CHARS else text[:_TITLE_CHARS].rstrip() + "…"


def get_history(session_id: str, limit: int = 0) -> list[dict]:
    """Retrieve rolling chat history for a session from SQLite database."""
    if limit <= 0:
        limit = config.MAX_MEMORY_TURNS * 2

    with db._get_connection() as conn:
        cur = conn.execute(
            """
            SELECT role, content FROM messages
            WHERE chat_id = ? ORDER BY timestamp DESC, rowid DESC LIMIT ?
            """,
            (session_id, limit),
        )
        return [dict(r) for r in cur.fetchall()][::-1]


def get_full_history(session_id: str) -> list[dict]:
    """Retrieve full chat history including metadata for a session."""
    with db._get_connection() as conn:
        cur = conn.execute(
            """
            SELECT id, role, content, request_id, mode, language,
                   latency_ms, retrieval_latency_ms, generation_latency_ms,
                   cached, timestamp, sources
            FROM messages WHERE chat_id = ? ORDER BY timestamp ASC
            """,
            (session_id,),
        )
        result = []
        for r in cur.fetchall():
            d = dict(r)
            d["cached"] = bool(d["cached"])
            d["sources"] = json.loads(d["sources"]) if d["sources"] else []
            result.append(d)
        return result


def get_all_user_chats(user_id: str) -> list[dict]:
    """Retrieve all chats belonging to a user, with their message count."""
    with db._get_connection() as conn:
        cur = conn.execute(
            """
            SELECT c.id, c.user_id, c.title, c.created_at, c.updated_at,
                   COUNT(m.id) as message_count
            FROM chats c
            LEFT JOIN messages m ON c.id = m.chat_id
            WHERE c.user_id = ?
            GROUP BY c.id
            ORDER BY c.updated_at DESC
            """,
            (user_id,),
        )
        return [dict(r) for r in cur.fetchall()]


def update_chat_title(chat_id: str, title: str) -> None:
    """Update chat title (e.g. set it to the first user message)."""
    with db._get_connection() as conn:
        conn.execute("UPDATE chats SET title = ? WHERE id = ?", (title, chat_id))
        conn.commit()


def clear_session(session_id: str) -> None:
    """Clear all messages in a chat session but keep the chat record."""
    now = datetime.now(UTC).isoformat()
    with db._get_connection() as conn:
        conn.execute("DELETE FROM messages WHERE chat_id = ?", (session_id,))
        conn.execute(
            "UPDATE chats SET title = ?, updated_at = ? WHERE id = ?",
            ("New chat", now, session_id),
        )
        conn.commit()


def delete_chat(session_id: str) -> None:
    """Delete a chat session and all associated messages from SQLite."""
    with db._get_connection() as conn:
        conn.execute("DELETE FROM messages WHERE chat_id = ?", (session_id,))
        conn.execute("DELETE FROM chats WHERE id = ?", (session_id,))
        conn.commit()


def list_sessions(user_id: str) -> list[str]:
    """List all session IDs associated with a user."""
    with db._get_connection() as conn:
        cur = conn.execute(
            "SELECT id FROM chats WHERE user_id = ? ORDER BY updated_at DESC",
            (user_id,),
        )
        return [r["id"] for r in cur.fetchall()]
