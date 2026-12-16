"""
ACID-compliant SQLite relational database layer.
Manages persistent storage for users, chats, messages, files (versioned), reports, notes, feedback, RAG metrics, and audit logs.
"""
from __future__ import annotations

import logging
import sqlite3
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Optional

import config

_logger = logging.getLogger(__name__)

DB_PATH = Path(config.DATA_DIR) / "rag_system.db"


class _ClosingConnection(sqlite3.Connection):
    """`with conn:` commits or rolls back, then closes (sqlite3 alone never closes)."""

    def __exit__(self, *exc):
        try:
            return super().__exit__(*exc)
        finally:
            self.close()


class DatabaseManager:
    def __init__(self, db_path: Path = DB_PATH):
        self.db_path = db_path
        self._init_db()

    def _get_connection(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path), timeout=30.0, factory=_ClosingConnection)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON;")
        conn.execute("PRAGMA journal_mode = WAL;")  # High-concurrency WAL mode
        return conn

    def _init_db(self):
        """Create relational tables if they do not exist."""
        _logger.info("Initializing relational database at %s...", self.db_path)
        with self._get_connection() as conn:
            # 1. Users table
            conn.execute("""
            CREATE TABLE IF NOT EXISTS users (
                id TEXT PRIMARY KEY,
                username TEXT UNIQUE NOT NULL,
                email TEXT UNIQUE NOT NULL,
                display_name TEXT,
                password_hash TEXT NOT NULL,
                avatar TEXT,
                preferences TEXT NOT NULL DEFAULT '{}',
                created_at TEXT NOT NULL,
                last_login TEXT
            );
            """)

            # 1b. Login sessions (only token hashes are stored)
            conn.execute("""
            CREATE TABLE IF NOT EXISTS sessions (
                token_hash TEXT PRIMARY KEY,
                user_id TEXT NOT NULL,
                created_at INTEGER NOT NULL,
                expires_at INTEGER NOT NULL,
                FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
            );
            """)
            conn.execute("CREATE INDEX IF NOT EXISTS idx_sessions_user ON sessions(user_id);")

            # 1c. Failed logins, for throttling (kept across restarts)
            conn.execute("""
            CREATE TABLE IF NOT EXISTS login_failures (
                target TEXT NOT NULL,      -- the username or email that was tried
                ts REAL NOT NULL           -- Unix time
            );
            """)
            conn.execute("CREATE INDEX IF NOT EXISTS idx_login_failures ON login_failures(target, ts);")

            # 1d. Support tickets
            conn.execute("""
            CREATE TABLE IF NOT EXISTS support_tickets (
                id TEXT PRIMARY KEY,
                user_id TEXT NOT NULL,
                subject TEXT NOT NULL,
                message TEXT NOT NULL,
                category TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'open',
                created_at TEXT NOT NULL,
                FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
            );
            """)
            conn.execute("CREATE INDEX IF NOT EXISTS idx_tickets_user ON support_tickets(user_id);")

            # 2. Files (versioned documents)
            conn.execute("""
            CREATE TABLE IF NOT EXISTS files (
                id TEXT PRIMARY KEY,
                filename TEXT NOT NULL,
                user_id TEXT NOT NULL,
                version INTEGER NOT NULL DEFAULT 1,
                size_bytes INTEGER NOT NULL,
                chunks INTEGER NOT NULL DEFAULT 0,
                tables INTEGER NOT NULL DEFAULT 0,
                pages INTEGER NOT NULL DEFAULT 0,
                state TEXT NOT NULL,
                ingested_at TEXT NOT NULL,
                is_active INTEGER NOT NULL DEFAULT 1,
                FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
            );
            """)
            conn.execute("CREATE INDEX IF NOT EXISTS idx_files_user ON files(user_id);")
            conn.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_files_user_name_ver ON files(user_id, filename, version);")

            # 3. Chats (conversations)
            conn.execute("""
            CREATE TABLE IF NOT EXISTS chats (
                id TEXT PRIMARY KEY,
                user_id TEXT NOT NULL,
                title TEXT NOT NULL,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
            );
            """)
            conn.execute("CREATE INDEX IF NOT EXISTS idx_chats_user ON chats(user_id);")

            # 4. Messages (chat turns)
            conn.execute("""
            CREATE TABLE IF NOT EXISTS messages (
                id TEXT PRIMARY KEY,
                chat_id TEXT NOT NULL,
                role TEXT NOT NULL,
                content TEXT NOT NULL,
                request_id TEXT,
                mode TEXT,
                language TEXT,
                latency_ms REAL,
                retrieval_latency_ms REAL,
                generation_latency_ms REAL,
                cached INTEGER DEFAULT 0,
                timestamp TEXT NOT NULL,
                sources TEXT,
                FOREIGN KEY (chat_id) REFERENCES chats(id) ON DELETE CASCADE
            );
            """)
            conn.execute("CREATE INDEX IF NOT EXISTS idx_messages_chat ON messages(chat_id);")

            # 5. Reports (summaries & full analytical documents)
            conn.execute("""
            CREATE TABLE IF NOT EXISTS reports (
                id TEXT PRIMARY KEY,
                user_id TEXT NOT NULL,
                chat_id TEXT,
                type TEXT NOT NULL, -- 'summary' | 'report'
                title TEXT NOT NULL,
                content TEXT NOT NULL,
                version INTEGER NOT NULL DEFAULT 1,
                created_at TEXT NOT NULL,
                FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE,
                FOREIGN KEY (chat_id) REFERENCES chats(id) ON DELETE SET NULL
            );
            """)
            conn.execute("CREATE INDEX IF NOT EXISTS idx_reports_user ON reports(user_id);")

            # 6. Notes (workspace scribbles)
            conn.execute("""
            CREATE TABLE IF NOT EXISTS notes (
                id TEXT PRIMARY KEY,
                user_id TEXT NOT NULL,
                chat_id TEXT,
                title TEXT NOT NULL,
                content TEXT NOT NULL,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE,
                FOREIGN KEY (chat_id) REFERENCES chats(id) ON DELETE SET NULL
            );
            """)
            conn.execute("CREATE INDEX IF NOT EXISTS idx_notes_user ON notes(user_id);")

            # 7. Feedback (👍/👎 question feedback)
            conn.execute("""
            CREATE TABLE IF NOT EXISTS feedback (
                id TEXT PRIMARY KEY,
                user_id TEXT NOT NULL,
                request_id TEXT NOT NULL,
                query TEXT NOT NULL,
                response TEXT NOT NULL,
                rating TEXT NOT NULL, -- 'up' | 'down'
                chunks TEXT NOT NULL DEFAULT '[]', -- JSON string
                session_id TEXT NOT NULL DEFAULT '',
                ts TEXT NOT NULL,
                FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
            );
            """)
            conn.execute("CREATE INDEX IF NOT EXISTS idx_feedback_request ON feedback(request_id);")

            # 8. Audit Trails (security & tracking)
            conn.execute("""
            CREATE TABLE IF NOT EXISTS audit_trails (
                id TEXT PRIMARY KEY,
                user_id TEXT,
                activity TEXT NOT NULL,
                details TEXT,
                ts TEXT NOT NULL,
                FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE SET NULL
            );
            """)
            conn.execute("CREATE INDEX IF NOT EXISTS idx_audit_user ON audit_trails(user_id);")

            # 9. RAG metrics (advanced query observability metrics & agent traces)
            conn.execute("""
            CREATE TABLE IF NOT EXISTS rag_metrics (
                id TEXT PRIMARY KEY,
                user_id TEXT NOT NULL,
                session_id TEXT NOT NULL,
                request_id TEXT UNIQUE NOT NULL,
                query TEXT NOT NULL,
                mode TEXT NOT NULL,
                model TEXT NOT NULL,
                language TEXT NOT NULL,
                retrieved_docs INTEGER NOT NULL DEFAULT 0,
                doc_sources TEXT NOT NULL DEFAULT '[]', -- JSON string list
                scores TEXT NOT NULL DEFAULT '[]', -- JSON string list
                precision_at_k REAL NOT NULL DEFAULT 0.0,
                recall_at_k REAL NOT NULL DEFAULT 0.0,
                mrr REAL NOT NULL DEFAULT 0.0,
                avg_similarity REAL NOT NULL DEFAULT 0.0,
                top_similarity REAL NOT NULL DEFAULT 0.0,
                hallucination_proxy REAL NOT NULL DEFAULT 0.0,
                uncertainty REAL NOT NULL DEFAULT 0.0,
                tokens_query INTEGER NOT NULL DEFAULT 0,
                tokens_context INTEGER NOT NULL DEFAULT 0,
                tokens_answer INTEGER NOT NULL DEFAULT 0,
                tokens_total INTEGER NOT NULL DEFAULT 0,
                cost REAL NOT NULL DEFAULT 0.0,
                retrieval_latency_ms REAL NOT NULL DEFAULT 0.0,
                generation_latency_ms REAL NOT NULL DEFAULT 0.0,
                total_latency_ms REAL NOT NULL DEFAULT 0.0,
                feedback TEXT, -- 'up' | 'down' | None
                agent_steps TEXT NOT NULL DEFAULT '[]', -- JSON string execution traces
                retrieval_logs TEXT NOT NULL DEFAULT '[]', -- JSON string detailed logs
                context_efficiency REAL NOT NULL DEFAULT 0.0,
                ts TEXT NOT NULL,
                FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
            );
            """)
            conn.execute("CREATE INDEX IF NOT EXISTS idx_metrics_user ON rag_metrics(user_id);")
            conn.execute("CREATE INDEX IF NOT EXISTS idx_metrics_session ON rag_metrics(session_id);")
            conn.execute("CREATE INDEX IF NOT EXISTS idx_metrics_request ON rag_metrics(request_id);")

            # Columns added after the first release: add them to existing databases.
            message_columns = {r[1] for r in conn.execute("PRAGMA table_info(messages)")}
            if "sources" not in message_columns:
                # JSON list of the passages an answer used, as shown under it
                conn.execute("ALTER TABLE messages ADD COLUMN sources TEXT")

            conn.commit()
        _logger.info("Relational database initialized successfully.")

    # ══════════════════════════════════════════════════════════════════
    # AUDIT TRAIL LOGGING
    # ══════════════════════════════════════════════════════════════════

    def log_audit(self, user_id: Optional[str], activity: str, details: Optional[str] = None):
        """Append an audit trail entry."""
        with self._get_connection() as conn:
            conn.execute(
                "INSERT INTO audit_trails (id, user_id, activity, details, ts) VALUES (?, ?, ?, ?, ?)",
                (
                    str(uuid.uuid4()),
                    user_id,
                    activity,
                    details,
                    datetime.now(UTC).isoformat(),
                ),
            )
            conn.commit()

    def get_audit_trails(self, user_id: str, limit: int = 100) -> list[dict]:
        """Fetch audit logs for a user."""
        with self._get_connection() as conn:
            cur = conn.execute(
                "SELECT * FROM audit_trails WHERE user_id = ? ORDER BY ts DESC LIMIT ?",
                (user_id, limit),
            )
            return [dict(r) for r in cur.fetchall()]


# Global Database Instance
db = DatabaseManager()
