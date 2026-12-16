"""State that must survive a restart lives in SQLite."""
import sqlite3
import time
import uuid

import pytest
from fastapi.testclient import TestClient

from core.auth import users
from core.memory.conversation import get_or_create_chat
from infra.db import DatabaseManager, db
from main import app

API = "/api/v1"
client = TestClient(app, raise_server_exceptions=False)


def new_user():
    r = client.post(f"{API}/auth/register",
                    json={"username": f"p-{uuid.uuid4().hex[:8]}", "password": "long enough pw"})
    return r.json()


def test_failed_logins_from_before_a_restart_still_count():
    user = new_user()
    with db._get_connection() as conn:     # what the previous process left behind
        conn.executemany("INSERT INTO login_failures (target, ts) VALUES (?, ?)",
                         [(user["username"], time.time() - 10)] * 10)
    r = client.post(f"{API}/auth/login",
                    json={"username": user["username"], "password": "long enough pw"})
    assert r.status_code == 429


def test_old_failures_expire_and_success_clears_them():
    user = new_user()
    with db._get_connection() as conn:
        conn.executemany("INSERT INTO login_failures (target, ts) VALUES (?, ?)",
                         [(user["username"], time.time() - 3600)] * 20)
    assert users.login(user["username"], "long enough pw")
    with db._get_connection() as conn:
        left = conn.execute("SELECT COUNT(*) FROM login_failures WHERE target = ?",
                            (user["username"],)).fetchone()[0]
    assert left == 0


def test_tickets_are_stored_in_the_database():
    user = new_user()
    h = {"Authorization": f"Bearer {user['token']}"}
    r = client.post(f"{API}/help/ticket", json={"subject": "s", "message": "m"}, headers=h)
    with db._get_connection() as conn:
        row = conn.execute("SELECT user_id, status FROM support_tickets WHERE id = ?",
                           (r.json()["ticket_id"],)).fetchone()
    assert tuple(row) == (user["id"], "open")
    assert [t["subject"] for t in client.get(f"{API}/help/tickets/x", headers=h).json()] == ["s"]


def test_chats_never_create_accounts():
    with pytest.raises(LookupError):
        get_or_create_chat(str(uuid.uuid4()), user_id="ghost")
    with db._get_connection() as conn:
        assert conn.execute("SELECT 1 FROM users WHERE id = 'ghost'").fetchone() is None


def test_schema_setup_is_idempotent_and_keeps_rows(tmp_path):
    path = tmp_path / "old.db"
    DatabaseManager(path)
    with sqlite3.connect(path) as conn:
        conn.execute("DROP TABLE support_tickets")      # as in a database from before
        conn.execute("DROP TABLE login_failures")
        conn.execute("INSERT INTO users (id, username, email, password_hash, created_at)"
                     " VALUES ('u1', 'old', 'old@x', 'h', 'now')")
    DatabaseManager(path)
    DatabaseManager(path)
    with sqlite3.connect(path) as conn:
        tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        assert {"support_tickets", "login_failures"} <= tables
        assert conn.execute("SELECT username FROM users").fetchall() == [("old",)]


def test_a_chat_is_named_after_its_first_question():
    from core.memory.conversation import add_turn, clear_session, get_all_user_chats
    user = new_user()
    chat = str(uuid.uuid4())
    get_or_create_chat(chat, user_id=user["id"])
    add_turn(chat, "user", "Comment fonctionne le  suivi des inventaires dans Cegid Orli ?", user["id"])
    add_turn(chat, "assistant", "Answer", user["id"])
    add_turn(chat, "user", "And then?", user["id"])
    title = next(c["title"] for c in get_all_user_chats(user["id"]) if c["id"] == chat)
    assert title == "Comment fonctionne le suivi des inventaire…"
    clear_session(chat)
    add_turn(chat, "user", "Short one", user["id"])
    assert next(c["title"] for c in get_all_user_chats(user["id"]) if c["id"] == chat) == "Short one"


def test_answers_keep_their_sources_after_a_reload():
    from core.memory.conversation import add_turn, get_full_history
    user = new_user()
    chat = str(uuid.uuid4())
    get_or_create_chat(chat, user_id=user["id"])
    sources = [{"source": "Orli.pdf", "page": 530, "score": 0.99, "text": "Déclaration de l'inventaire"}]
    add_turn(chat, "user", "Question", user["id"])
    add_turn(chat, "assistant", "Answer [1]", user["id"], sources=sources)
    saved = get_full_history(chat)
    assert saved[0]["sources"] == [] and saved[1]["sources"] == sources


def test_old_databases_get_the_sources_column(tmp_path):
    path = tmp_path / "old.db"
    DatabaseManager(path)
    with sqlite3.connect(path) as conn:
        conn.execute("ALTER TABLE messages DROP COLUMN sources")
    DatabaseManager(path)
    with sqlite3.connect(path) as conn:
        assert "sources" in {r[1] for r in conn.execute("PRAGMA table_info(messages)")}
