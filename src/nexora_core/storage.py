"""SQLite persistence for local NEXORA conversations and user-approved memories."""
from __future__ import annotations

import json
import os
import sqlite3
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path


def default_data_dir() -> Path:
    override = os.environ.get("NEXORA_DATA_DIR")
    if override:
        return Path(override).expanduser()
    if os.name == "nt":
        root = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData/Local"))
        return root / "NEXORA AI"
    return Path.home() / ".local" / "share" / "nexora-ai"


class ConversationStore:
    def __init__(self, db_path: Path | None = None) -> None:
        self.db_path = db_path or (default_data_dir() / "conversations.sqlite3")
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        with self._db() as db:
            db.execute("""CREATE TABLE IF NOT EXISTS conversations (
                id TEXT PRIMARY KEY, title TEXT NOT NULL,
                created_at TEXT NOT NULL, updated_at TEXT NOT NULL
            )""")
            db.execute("""CREATE TABLE IF NOT EXISTS messages (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                conversation_id TEXT NOT NULL REFERENCES conversations(id),
                role TEXT NOT NULL CHECK(role IN ('user','assistant')),
                content TEXT NOT NULL, created_at TEXT NOT NULL
            )""")
            db.execute("CREATE INDEX IF NOT EXISTS idx_messages_conversation ON messages(conversation_id, id)")
            db.execute("""CREATE TABLE IF NOT EXISTS memories (
                id TEXT PRIMARY KEY, content TEXT NOT NULL,
                created_at TEXT NOT NULL, updated_at TEXT NOT NULL
            )""")
            db.execute("CREATE INDEX IF NOT EXISTS idx_memories_updated ON memories(updated_at DESC)")
            db.execute("""CREATE TABLE IF NOT EXISTS app_settings (id INTEGER PRIMARY KEY CHECK(id=1), value TEXT NOT NULL)""")

    def _connect(self) -> sqlite3.Connection:
        db = sqlite3.connect(self.db_path, timeout=10)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        return db

    @contextmanager
    def _db(self):
        db = self._connect()
        try:
            with db:
                yield db
        finally:
            db.close()

    @staticmethod
    def _now() -> str:
        return datetime.now(timezone.utc).isoformat()

    def create(self, title: str = "Nuevo chat") -> dict:
        conversation_id = str(uuid.uuid4())
        now = self._now()
        with self._connect() as db:
            db.execute("INSERT INTO conversations VALUES (?, ?, ?, ?)",
                       (conversation_id, title[:80] or "Nuevo chat", now, now))
        return {"id": conversation_id, "title": title[:80] or "Nuevo chat",
                "created_at": now, "updated_at": now}

    def list(self) -> list[dict]:
        with self._connect() as db:
            rows = db.execute("SELECT c.*, (SELECT content FROM messages m WHERE m.conversation_id=c.id ORDER BY id DESC LIMIT 1) AS preview FROM conversations c ORDER BY updated_at DESC LIMIT 100").fetchall()
        return [dict(row) for row in rows]

    def add_message(self, conversation_id: str, role: str, content: str) -> None:
        now = self._now()
        with self._connect() as db:
            exists = db.execute("SELECT 1 FROM conversations WHERE id=?", (conversation_id,)).fetchone()
            if not exists:
                raise KeyError(conversation_id)
            db.execute("INSERT INTO messages(conversation_id, role, content, created_at) VALUES (?, ?, ?, ?)",
                       (conversation_id, role, content, now))
            if role == "user":
                db.execute("UPDATE conversations SET title=CASE WHEN title='Nuevo chat' THEN ? ELSE title END, updated_at=? WHERE id=?",
                           (content[:60], now, conversation_id))
            else:
                db.execute("UPDATE conversations SET updated_at=? WHERE id=?", (now, conversation_id))

    def messages(self, conversation_id: str) -> list[dict] | None:
        with self._connect() as db:
            if not db.execute("SELECT 1 FROM conversations WHERE id=?", (conversation_id,)).fetchone():
                return None
            rows = db.execute("SELECT id, role, content, created_at FROM messages WHERE conversation_id=? ORDER BY id", (conversation_id,)).fetchall()
        return [dict(row) for row in rows]

    def rename_conversation(self, conversation_id: str, title: str) -> dict | None:
        value = title.strip()
        if not value or len(value) > 80:
            raise ValueError("Title must contain 1 to 80 characters.")
        now = self._now()
        with self._connect() as db:
            cursor = db.execute("UPDATE conversations SET title=?, updated_at=? WHERE id=?",
                                (value, now, conversation_id))
            if cursor.rowcount == 0:
                return None
            row = db.execute("SELECT id, title, created_at, updated_at FROM conversations WHERE id=?",
                             (conversation_id,)).fetchone()
        return dict(row)

    def delete_conversation(self, conversation_id: str) -> bool:
        with self._connect() as db:
            exists = db.execute("SELECT 1 FROM conversations WHERE id=?", (conversation_id,)).fetchone()
            if not exists:
                return False
            db.execute("DELETE FROM messages WHERE conversation_id=?", (conversation_id,))
            db.execute("DELETE FROM conversations WHERE id=?", (conversation_id,))
        return True

    def add_memory(self, content: str) -> dict:
        """Save a memory only when explicitly submitted by the local user."""
        value = content.strip()
        if not value or len(value) > 2000:
            raise ValueError("Memory must contain 1 to 2000 characters.")
        memory_id = str(uuid.uuid4())
        now = self._now()
        with self._connect() as db:
            db.execute("INSERT INTO memories VALUES (?, ?, ?, ?)",
                       (memory_id, value, now, now))
        return {"id": memory_id, "content": value, "created_at": now, "updated_at": now}

    def list_memories(self) -> list[dict]:
        with self._connect() as db:
            rows = db.execute(
                "SELECT id, content, created_at, updated_at FROM memories ORDER BY updated_at DESC LIMIT 500"
            ).fetchall()
        return [dict(row) for row in rows]

    def delete_memory(self, memory_id: str) -> bool:
        with self._connect() as db:
            cursor = db.execute("DELETE FROM memories WHERE id=?", (memory_id,))
        return cursor.rowcount > 0


    def get_settings(self) -> dict:
        defaults = {"temperature": 0.7, "max_tokens": 1024, "system_prompt": "Eres NEXORA, un asistente útil, claro y honesto. Responde en el idioma del usuario."}
        with self._connect() as db:
            row = db.execute("SELECT value FROM app_settings WHERE id=1").fetchone()
        if not row:
            return defaults
        try:
            saved = json.loads(row["value"])
        except (TypeError, json.JSONDecodeError):
            return defaults
        return {**defaults, **saved}

    def save_settings(self, settings: dict) -> dict:
        value = json.dumps(settings, ensure_ascii=False)
        with self._connect() as db:
            db.execute("INSERT INTO app_settings(id, value) VALUES (1, ?) ON CONFLICT(id) DO UPDATE SET value=excluded.value", (value,))
        return self.get_settings()
