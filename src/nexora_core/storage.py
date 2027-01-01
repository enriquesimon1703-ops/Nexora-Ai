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
            db.execute("""CREATE TABLE IF NOT EXISTS media_workflows (
                id TEXT PRIMARY KEY, name TEXT NOT NULL, kind TEXT NOT NULL CHECK(kind IN ('image','video')),
                workflow TEXT NOT NULL, created_at TEXT NOT NULL, updated_at TEXT NOT NULL
            )""")
            db.execute("CREATE INDEX IF NOT EXISTS idx_media_workflows_kind ON media_workflows(kind, updated_at DESC)")
            db.execute("""CREATE TABLE IF NOT EXISTS media_presets (
                id TEXT PRIMARY KEY, name TEXT NOT NULL, kind TEXT NOT NULL CHECK(kind IN ('image','video')),
                settings TEXT NOT NULL, created_at TEXT NOT NULL, updated_at TEXT NOT NULL
            )""")
            db.execute("CREATE INDEX IF NOT EXISTS idx_media_presets_kind ON media_presets(kind, updated_at DESC)")
            db.execute("""CREATE TABLE IF NOT EXISTS media_jobs (
                id TEXT PRIMARY KEY, kind TEXT NOT NULL CHECK(kind IN ('image','video')),
                prompt TEXT NOT NULL, status TEXT NOT NULL, outputs TEXT NOT NULL DEFAULT '[]',
                created_at TEXT NOT NULL, updated_at TEXT NOT NULL
            )""")
            db.execute("CREATE INDEX IF NOT EXISTS idx_media_jobs_created ON media_jobs(created_at DESC)")
            db.execute("""CREATE TABLE IF NOT EXISTS media_assets (
                id TEXT PRIMARY KEY, job_id TEXT NOT NULL, kind TEXT NOT NULL CHECK(kind IN ('image','video')),
                prompt TEXT NOT NULL, filename TEXT NOT NULL UNIQUE, mime_type TEXT NOT NULL,
                size INTEGER NOT NULL, created_at TEXT NOT NULL
            )""")
            db.execute("CREATE INDEX IF NOT EXISTS idx_media_assets_created ON media_assets(created_at DESC)")
            db.execute("CREATE INDEX IF NOT EXISTS idx_media_assets_kind_created ON media_assets(kind, created_at DESC)")
            columns = {row["name"] for row in db.execute("PRAGMA table_info(media_assets)").fetchall()}
            if "is_favorite" not in columns:
                db.execute("ALTER TABLE media_assets ADD COLUMN is_favorite INTEGER NOT NULL DEFAULT 0")
            if "tags" not in columns:
                db.execute("ALTER TABLE media_assets ADD COLUMN tags TEXT NOT NULL DEFAULT '[]'")
            db.execute("""CREATE TABLE IF NOT EXISTS media_collections (
                id TEXT PRIMARY KEY, name TEXT NOT NULL UNIQUE COLLATE NOCASE,
                created_at TEXT NOT NULL
            )""")
            db.execute("""CREATE TABLE IF NOT EXISTS media_asset_collections (
                asset_id TEXT NOT NULL REFERENCES media_assets(id) ON DELETE CASCADE,
                collection_id TEXT NOT NULL REFERENCES media_collections(id) ON DELETE CASCADE,
                PRIMARY KEY(asset_id, collection_id)
            )""")
            db.execute("CREATE INDEX IF NOT EXISTS idx_media_asset_collections_collection ON media_asset_collections(collection_id, asset_id)")
            db.execute("""CREATE TABLE IF NOT EXISTS paired_devices (
                id TEXT PRIMARY KEY, label TEXT NOT NULL,
                key_fingerprint TEXT NOT NULL UNIQUE,
                permissions TEXT NOT NULL,
                status TEXT NOT NULL CHECK(status IN ('active','revoked')),
                created_at TEXT NOT NULL, updated_at TEXT NOT NULL,
                revoked_at TEXT
            )""")
            db.execute("CREATE INDEX IF NOT EXISTS idx_paired_devices_status ON paired_devices(status, updated_at DESC)")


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

    def export_conversations(self) -> dict:
        """Return a versioned, portable backup of conversations and messages."""
        with self._connect() as db:
            conversations = db.execute(
                "SELECT id, title, created_at, updated_at FROM conversations ORDER BY created_at, id"
            ).fetchall()
            result = []
            for conversation in conversations:
                messages = db.execute(
                    "SELECT role, content, created_at FROM messages WHERE conversation_id=? ORDER BY id",
                    (conversation["id"],),
                ).fetchall()
                result.append({**dict(conversation), "messages": [dict(message) for message in messages]})
        return {"format": "nexora-conversations", "version": 1,
                "exported_at": self._now(), "conversations": result}

    def import_conversations(self, backup: dict) -> dict:
        """Validate the complete backup, then merge new conversation IDs atomically."""
        if not isinstance(backup, dict) or backup.get("format") != "nexora-conversations" or backup.get("version") != 1:
            raise ValueError("El archivo no es una copia de conversaciones NEXORA compatible.")
        conversations = backup.get("conversations")
        if not isinstance(conversations, list) or len(conversations) > 1000:
            raise ValueError("La copia debe contener como máximo 1000 conversaciones.")
        validated, seen_ids, total_messages = [], set(), 0
        for item in conversations:
            if not isinstance(item, dict):
                raise ValueError("La copia contiene una conversación no válida.")
            conversation_id, title = item.get("id"), item.get("title")
            created_at, updated_at, messages = item.get("created_at"), item.get("updated_at"), item.get("messages")
            if not isinstance(conversation_id, str) or len(conversation_id) > 64:
                raise ValueError("La copia contiene un identificador no válido.")
            try:
                uuid.UUID(conversation_id)
            except (ValueError, AttributeError):
                raise ValueError("La copia contiene un identificador no válido.") from None
            if conversation_id in seen_ids:
                raise ValueError("La copia contiene conversaciones duplicadas.")
            seen_ids.add(conversation_id)
            if not isinstance(title, str) or not title.strip() or len(title) > 80:
                raise ValueError("La copia contiene un título no válido.")
            if not isinstance(created_at, str) or not isinstance(updated_at, str) or not isinstance(messages, list):
                raise ValueError("La copia contiene fechas o mensajes no válidos.")
            clean_messages = []
            for message in messages:
                if not isinstance(message, dict):
                    raise ValueError("La copia contiene un mensaje no válido.")
                role, content, created = message.get("role"), message.get("content"), message.get("created_at")
                if role not in ("user", "assistant") or not isinstance(content, str) or len(content) > 100000 or not isinstance(created, str):
                    raise ValueError("La copia contiene un mensaje con datos no válidos.")
                clean_messages.append((role, content, created))
            total_messages += len(clean_messages)
            if total_messages > 20000:
                raise ValueError("La copia supera el límite de 20000 mensajes.")
            validated.append((conversation_id, title.strip(), created_at, updated_at, clean_messages))
        imported = skipped = imported_messages = 0
        with self._connect() as db:
            for conversation_id, title, created_at, updated_at, messages in validated:
                if db.execute("SELECT 1 FROM conversations WHERE id=?", (conversation_id,)).fetchone():
                    skipped += 1
                    continue
                db.execute("INSERT INTO conversations(id,title,created_at,updated_at) VALUES(?,?,?,?)",
                           (conversation_id, title, created_at, updated_at))
                db.executemany(
                    "INSERT INTO messages(conversation_id,role,content,created_at) VALUES(?,?,?,?)",
                    [(conversation_id, role, content, created) for role, content, created in messages],
                )
                imported += 1
                imported_messages += len(messages)
        return {"imported": imported, "skipped": skipped, "messages": imported_messages}

    def add_memory(self, content: str) -> dict:
        """Save a memory only when explicitly submitted by the local user."""
        value = content.strip()
        if not value or len(value) > 2000:
            raise ValueError("Memory must contain 1 to 2000 characters.")
        memory_id = str(uuid.uuid4())
        now = self._now()
        with self._connect() as db:
            existing = db.execute(
                "SELECT id, content, created_at, updated_at FROM memories "
                "WHERE content = ? COLLATE NOCASE ORDER BY updated_at DESC LIMIT 1",
                (value,),
            ).fetchone()
            if existing:
                return dict(existing)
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
        defaults = {"temperature": 0.7, "max_tokens": 1024, "context_size": 4096, "gpu_layers": 0, "system_prompt": "Eres NEXORA, un asistente útil, claro y honesto. Responde en el idioma del usuario."}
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

    def save_media_workflow(self, name: str, kind: str, workflow: dict) -> dict:
        """Persist a user-supplied, validated ComfyUI workflow profile."""
        clean_name = name.strip()
        if not clean_name or len(clean_name) > 80 or kind not in ("image", "video") or not isinstance(workflow, dict):
            raise ValueError("Perfil multimedia no válido.")
        encoded = json.dumps(workflow, ensure_ascii=False)
        if len(encoded.encode("utf-8")) > 2 * 1024 * 1024:
            raise ValueError("El workflow supera el límite de 2 MB.")
        now = self._now()
        profile_id = str(uuid.uuid4())
        with self._connect() as db:
            db.execute("INSERT INTO media_workflows VALUES (?, ?, ?, ?, ?, ?)",
                       (profile_id, clean_name, kind, encoded, now, now))
        return {"id": profile_id, "name": clean_name, "kind": kind,
                "workflow": workflow, "created_at": now, "updated_at": now}

    def list_media_workflows(self, kind: str | None = None) -> list[dict]:
        with self._connect() as db:
            if kind in ("image", "video"):
                rows = db.execute("SELECT * FROM media_workflows WHERE kind=? ORDER BY updated_at DESC", (kind,)).fetchall()
            else:
                rows = db.execute("SELECT * FROM media_workflows ORDER BY updated_at DESC").fetchall()
        result = []
        for row in rows:
            try:
                workflow = json.loads(row["workflow"])
            except (TypeError, json.JSONDecodeError):
                continue
            result.append({"id": row["id"], "name": row["name"], "kind": row["kind"],
                           "workflow": workflow, "created_at": row["created_at"],
                           "updated_at": row["updated_at"]})
        return result

    def delete_media_workflow(self, profile_id: str) -> bool:
        with self._connect() as db:
            cursor = db.execute("DELETE FROM media_workflows WHERE id=?", (profile_id,))
        return cursor.rowcount > 0



    def save_media_preset(self, name: str, kind: str, settings: dict) -> dict:
        """Persist validated, descriptive generation preferences."""
        clean_name = name.strip()
        if not clean_name or len(clean_name) > 80 or kind not in ("image", "video") or not isinstance(settings, dict):
            raise ValueError("Preset multimedia no válido.")
        encoded = json.dumps(settings, ensure_ascii=False)
        if len(encoded.encode("utf-8")) > 16 * 1024:
            raise ValueError("El preset supera el límite de 16 KB.")
        now = self._now()
        preset_id = str(uuid.uuid4())
        with self._connect() as db:
            db.execute("INSERT INTO media_presets VALUES (?, ?, ?, ?, ?, ?)",
                       (preset_id, clean_name, kind, encoded, now, now))
        return {"id": preset_id, "name": clean_name, "kind": kind,
                "settings": settings, "created_at": now, "updated_at": now}

    def list_media_presets(self, kind: str | None = None) -> list[dict]:
        with self._connect() as db:
            if kind in ("image", "video"):
                rows = db.execute("SELECT * FROM media_presets WHERE kind=? ORDER BY updated_at DESC", (kind,)).fetchall()
            else:
                rows = db.execute("SELECT * FROM media_presets ORDER BY updated_at DESC").fetchall()
        result = []
        for row in rows:
            try:
                settings = json.loads(row["settings"])
            except (TypeError, json.JSONDecodeError):
                continue
            result.append({"id": row["id"], "name": row["name"], "kind": row["kind"],
                           "settings": settings, "created_at": row["created_at"],
                           "updated_at": row["updated_at"]})
        return result

    def delete_media_preset(self, preset_id: str) -> bool:
        with self._connect() as db:
            cursor = db.execute("DELETE FROM media_presets WHERE id=?", (preset_id,))
        return cursor.rowcount > 0


    def save_media_job(self, job_id: str, kind: str, prompt: str,
                       status: str = "queued", outputs: list | None = None) -> dict:
        """Persist local media job metadata so the desktop UI can recover history."""
        if (not isinstance(job_id, str) or not job_id or len(job_id) > 128
                or any(ch not in "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789-_" for ch in job_id)
                or kind not in ("image", "video") or not isinstance(prompt, str)
                or len(prompt) > 4000 or status not in ("queued", "running", "completed", "failed", "cancelled", "unknown")):
            raise ValueError("Registro de tarea multimedia no válido.")
        safe_outputs = outputs if isinstance(outputs, list) else []
        if len(safe_outputs) > 100:
            raise ValueError("Demasiados archivos de salida.")
        encoded = json.dumps(safe_outputs, ensure_ascii=False)
        if len(encoded.encode("utf-8")) > 64 * 1024:
            raise ValueError("Los metadatos de salida superan el límite permitido.")
        now = self._now()
        with self._connect() as db:
            existing = db.execute("SELECT created_at FROM media_jobs WHERE id=?", (job_id,)).fetchone()
            created = existing["created_at"] if existing else now
            db.execute("""INSERT INTO media_jobs(id,kind,prompt,status,outputs,created_at,updated_at)
                          VALUES(?,?,?,?,?,?,?)
                          ON CONFLICT(id) DO UPDATE SET status=excluded.status,
                          outputs=excluded.outputs, updated_at=excluded.updated_at""",
                       (job_id, kind, prompt, status, encoded, created, now))
            db.execute("DELETE FROM media_jobs WHERE id NOT IN (SELECT id FROM media_jobs ORDER BY created_at DESC LIMIT 200)")
        return {"job_id": job_id, "kind": kind, "prompt": prompt, "status": status,
                "outputs": safe_outputs, "created_at": created, "updated_at": now}

    def get_media_job(self, job_id: str) -> dict | None:
        with self._connect() as db:
            row = db.execute("SELECT * FROM media_jobs WHERE id=?", (job_id,)).fetchone()
        if row is None:
            return None
        try:
            outputs = json.loads(row["outputs"])
        except (TypeError, json.JSONDecodeError):
            outputs = []
        return {"job_id": row["id"], "kind": row["kind"], "prompt": row["prompt"],
                "status": row["status"], "outputs": outputs,
                "created_at": row["created_at"], "updated_at": row["updated_at"]}

    def list_media_jobs(self, limit: int = 50) -> list[dict]:
        bounded = max(1, min(int(limit), 100))
        with self._connect() as db:
            rows = db.execute("SELECT * FROM media_jobs ORDER BY created_at DESC LIMIT ?",
                              (bounded,)).fetchall()
        result = []
        for row in rows:
            try:
                outputs = json.loads(row["outputs"])
            except (TypeError, json.JSONDecodeError):
                outputs = []
            result.append({"job_id": row["id"], "kind": row["kind"], "prompt": row["prompt"],
                           "status": row["status"], "outputs": outputs,
                           "created_at": row["created_at"], "updated_at": row["updated_at"]})
        return result

    def delete_media_job(self, job_id: str) -> bool:
        with self._connect() as db:
            cursor = db.execute("DELETE FROM media_jobs WHERE id=?", (job_id,))
        return cursor.rowcount > 0

    def save_media_asset(self, asset_id: str, job_id: str, kind: str, prompt: str,
                         filename: str, mime_type: str, size: int) -> dict:
        """Persist metadata for a media file copied into NEXORA's private library."""
        try:
            uuid.UUID(asset_id)
        except (ValueError, AttributeError):
            raise ValueError("Identificador de archivo no válido.") from None
        if (not isinstance(job_id, str) or not job_id or len(job_id) > 128
                or kind not in ("image", "video") or not isinstance(prompt, str)
                or len(prompt) > 4000 or not isinstance(filename, str)
                or filename != asset_id + (".png" if mime_type == "image/png" else
                    ".jpg" if mime_type == "image/jpeg" else ".webp" if mime_type == "image/webp" else
                    ".gif" if mime_type == "image/gif" else ".mp4" if mime_type == "video/mp4" else
                    ".webm" if mime_type == "video/webm" else "")
                or mime_type not in ("image/png", "image/jpeg", "image/webp", "image/gif", "video/mp4", "video/webm")
                or not isinstance(size, int) or isinstance(size, bool) or not 1 <= size <= 100 * 1024 * 1024):
            raise ValueError("Metadatos de archivo multimedia no válidos.")
        if (kind == "image") != mime_type.startswith("image/"):
            raise ValueError("El tipo de archivo no coincide con la categoría.")
        now = self._now()
        with self._connect() as db:
            db.execute("""INSERT INTO media_assets(id,job_id,kind,prompt,filename,mime_type,size,created_at)
                          VALUES(?,?,?,?,?,?,?,?)""",
                       (asset_id, job_id, kind, prompt, filename, mime_type, size, now))
        return {"id": asset_id, "job_id": job_id, "kind": kind, "prompt": prompt,
                "filename": filename, "mime_type": mime_type, "size": size, "created_at": now}

    def _media_asset_dict(self, db: sqlite3.Connection, row: sqlite3.Row) -> dict:
        asset = dict(row)
        try:
            asset["tags"] = json.loads(asset.get("tags") or "[]")
        except (TypeError, json.JSONDecodeError):
            asset["tags"] = []
        asset["is_favorite"] = bool(asset.get("is_favorite", 0))
        asset["collections"] = [dict(item) for item in db.execute(
            """SELECT c.id,c.name FROM media_collections c
               JOIN media_asset_collections ac ON ac.collection_id=c.id
               WHERE ac.asset_id=? ORDER BY c.name COLLATE NOCASE""", (asset["id"],)
        ).fetchall()]
        return asset

    def get_media_asset(self, asset_id: str) -> dict | None:
        with self._connect() as db:
            row = db.execute("SELECT * FROM media_assets WHERE id=?", (asset_id,)).fetchone()
            return self._media_asset_dict(db, row) if row else None

    def list_media_assets(self, kind: str | None = None, query: str = "", limit: int = 50,
                          favorite: bool = False, collection_id: str | None = None,
                          tag: str = "") -> list[dict]:
        bounded = max(1, min(int(limit), 100))
        clauses, params = [], []
        if kind in ("image", "video"):
            clauses.append("kind=?")
            params.append(kind)
        if query:
            clauses.append("(instr(lower(prompt), lower(?)) > 0 OR instr(lower(filename), lower(?)) > 0)")
            params.extend((query, query))
        if favorite:
            clauses.append("is_favorite=1")
        if collection_id:
            clauses.append("EXISTS (SELECT 1 FROM media_asset_collections ac WHERE ac.asset_id=media_assets.id AND ac.collection_id=?)")
            params.append(collection_id)
        if tag:
            clauses.append("EXISTS (SELECT 1 FROM json_each(media_assets.tags) WHERE lower(value)=lower(?))")
            params.append(tag)
        where = (" WHERE " + " AND ".join(clauses)) if clauses else ""
        with self._connect() as db:
            rows = db.execute("SELECT * FROM media_assets" + where + " ORDER BY created_at DESC LIMIT ?",
                              (*params, bounded)).fetchall()
            return [self._media_asset_dict(db, row) for row in rows]

    def update_media_asset_metadata(self, asset_id: str, is_favorite: bool,
                                    tags: list[str], collection_ids: list[str]) -> dict | None:
        if not isinstance(is_favorite, bool) or not isinstance(tags, list) or len(tags) > 20:
            raise ValueError("Metadatos de biblioteca no válidos.")
        clean_tags = []
        for tag in tags:
            if not isinstance(tag, str):
                raise ValueError("Cada etiqueta debe ser texto.")
            value = tag.strip()
            if not value or len(value) > 30:
                raise ValueError("Cada etiqueta debe contener entre 1 y 30 caracteres.")
            if value.casefold() not in {item.casefold() for item in clean_tags}:
                clean_tags.append(value)
        if not isinstance(collection_ids, list) or len(collection_ids) > 20:
            raise ValueError("Selecciona como máximo 20 colecciones.")
        if any(not isinstance(item, str) or len(item) > 64 for item in collection_ids):
            raise ValueError("Identificador de colección no válido.")
        unique_ids = list(dict.fromkeys(collection_ids))
        with self._connect() as db:
            if not db.execute("SELECT 1 FROM media_assets WHERE id=?", (asset_id,)).fetchone():
                return None
            for collection_id in unique_ids:
                if not db.execute("SELECT 1 FROM media_collections WHERE id=?", (collection_id,)).fetchone():
                    raise ValueError("Una de las colecciones seleccionadas ya no existe.")
            db.execute("UPDATE media_assets SET is_favorite=?, tags=? WHERE id=?",
                       (int(is_favorite), json.dumps(clean_tags, ensure_ascii=False), asset_id))
            db.execute("DELETE FROM media_asset_collections WHERE asset_id=?", (asset_id,))
            db.executemany("INSERT INTO media_asset_collections(asset_id,collection_id) VALUES(?,?)",
                           [(asset_id, item) for item in unique_ids])
            row = db.execute("SELECT * FROM media_assets WHERE id=?", (asset_id,)).fetchone()
            return self._media_asset_dict(db, row)

    def create_media_collection(self, name: str) -> dict:
        if not isinstance(name, str) or not name.strip() or len(name.strip()) > 60:
            raise ValueError("El nombre debe contener entre 1 y 60 caracteres.")
        collection_id, now, clean_name = str(uuid.uuid4()), self._now(), name.strip()
        with self._connect() as db:
            try:
                db.execute("INSERT INTO media_collections(id,name,created_at) VALUES(?,?,?)",
                           (collection_id, clean_name, now))
            except sqlite3.IntegrityError:
                raise ValueError("Ya existe una colección con ese nombre.") from None
        return {"id": collection_id, "name": clean_name, "created_at": now}

    def list_media_collections(self) -> list[dict]:
        with self._connect() as db:
            rows = db.execute("""SELECT c.id,c.name,c.created_at,COUNT(ac.asset_id) AS asset_count
                FROM media_collections c LEFT JOIN media_asset_collections ac ON ac.collection_id=c.id
                GROUP BY c.id ORDER BY c.name COLLATE NOCASE""").fetchall()
        return [dict(row) for row in rows]

    def delete_media_collection(self, collection_id: str) -> bool:
        with self._connect() as db:
            cursor = db.execute("DELETE FROM media_collections WHERE id=?", (collection_id,))
        return cursor.rowcount > 0

    def delete_media_asset(self, asset_id: str) -> bool:
        with self._connect() as db:
            cursor = db.execute("DELETE FROM media_assets WHERE id=?", (asset_id,))
        return cursor.rowcount > 0


    # Local registry groundwork only. No network pairing or cryptographic handshake
    # is implemented here; callers must verify device identity before registration.
    DEVICE_PERMISSIONS = frozenset({"chat:read_write"})

    @staticmethod
    def _validate_device_id(device_id: str) -> str:
        try:
            return str(uuid.UUID(device_id))
        except (ValueError, TypeError, AttributeError):
            raise ValueError("Identificador de dispositivo no válido.") from None

    def register_paired_device(self, device_id: str, label: str,
                               key_fingerprint: str,
                               permissions: list[str] | None = None) -> dict:
        """Register a device only after an external, reviewed handshake has verified it."""
        clean_id = self._validate_device_id(device_id)
        if not isinstance(label, str) or not label.strip() or len(label.strip()) > 80:
            raise ValueError("El nombre del dispositivo debe contener entre 1 y 80 caracteres.")
        if (not isinstance(key_fingerprint, str) or len(key_fingerprint) != 64
                or any(char not in "0123456789abcdef" for char in key_fingerprint.lower())):
            raise ValueError("La huella de clave debe ser SHA-256 hexadecimal.")
        requested = ["chat:read_write"] if permissions is None else permissions
        if (not isinstance(requested, list) or len(requested) > 1
                or any(not isinstance(item, str) or item not in self.DEVICE_PERMISSIONS
                       for item in requested)
                or len(set(requested)) != len(requested)):
            raise ValueError("Permisos de dispositivo no válidos.")
        now = self._now()
        clean_label = label.strip()
        encoded_permissions = json.dumps(sorted(requested))
        with self._connect() as db:
            try:
                db.execute(
                    """INSERT INTO paired_devices
                       (id,label,key_fingerprint,permissions,status,created_at,updated_at,revoked_at)
                       VALUES(?,?,?,?, 'active',?,?,NULL)""",
                    (clean_id, clean_label, key_fingerprint.lower(),
                     encoded_permissions, now, now),
                )
            except sqlite3.IntegrityError:
                raise ValueError("El dispositivo o la huella de clave ya están registrados.") from None
        return {"id": clean_id, "label": clean_label,
                "key_fingerprint": key_fingerprint.lower(),
                "permissions": sorted(requested), "status": "active",
                "created_at": now, "updated_at": now, "revoked_at": None}

    def list_paired_devices(self, include_revoked: bool = True) -> list[dict]:
        with self._connect() as db:
            if include_revoked:
                rows = db.execute(
                    "SELECT * FROM paired_devices ORDER BY created_at DESC, id"
                ).fetchall()
            else:
                rows = db.execute(
                    "SELECT * FROM paired_devices WHERE status='active' ORDER BY created_at DESC, id"
                ).fetchall()
        result = []
        for row in rows:
            item = dict(row)
            try:
                item["permissions"] = json.loads(item["permissions"])
            except (TypeError, json.JSONDecodeError):
                item["permissions"] = []
            result.append(item)
        return result

    def revoke_paired_device(self, device_id: str) -> bool:
        clean_id = self._validate_device_id(device_id)
        now = self._now()
        with self._connect() as db:
            cursor = db.execute(
                """UPDATE paired_devices SET status='revoked', updated_at=?, revoked_at=?
                   WHERE id=? AND status='active'""",
                (now, now, clean_id),
            )
        return cursor.rowcount == 1

    def paired_device_allows(self, device_id: str, permission: str) -> bool:
        """Fail closed: only active devices with an explicitly stored permission pass."""
        try:
            clean_id = self._validate_device_id(device_id)
        except ValueError:
            return False
        if permission not in self.DEVICE_PERMISSIONS:
            return False
        with self._connect() as db:
            row = db.execute(
                "SELECT permissions FROM paired_devices WHERE id=? AND status='active'",
                (clean_id,),
            ).fetchone()
        if not row:
            return False
        try:
            permissions = json.loads(row["permissions"])
        except (TypeError, json.JSONDecodeError):
            return False
        return isinstance(permissions, list) and permission in permissions

    def update_paired_device_permissions(self, device_id: str,
                                         permissions: list[str]) -> dict | None:
        clean_id = self._validate_device_id(device_id)
        if (not isinstance(permissions, list) or len(permissions) > 1
                or any(not isinstance(item, str) or item not in self.DEVICE_PERMISSIONS
                       for item in permissions)
                or len(set(permissions)) != len(permissions)):
            raise ValueError("Permisos de dispositivo no válidos.")
        encoded = json.dumps(sorted(permissions))
        now = self._now()
        with self._connect() as db:
            cursor = db.execute(
                """UPDATE paired_devices SET permissions=?, updated_at=?
                   WHERE id=? AND status='active'""",
                (encoded, now, clean_id),
            )
            if cursor.rowcount != 1:
                return None
            row = db.execute("SELECT * FROM paired_devices WHERE id=?", (clean_id,)).fetchone()
        item = dict(row)
        item["permissions"] = json.loads(item["permissions"])
        return item
