"""Thread-safe, DPAPI-encrypted SQLite persistence with corruption recovery and in-memory FTS5.

Security & reliability invariants:
- No plaintext sensitive payloads are stored in SQLite tables or on-disk indexes.
- Every sensitive JSON record is DPAPI-encrypted (`BLOB`) for the current Windows user.
- Full-text search uses an ephemeral `:memory:` SQLite FTS5 index built on demand from
  decrypted records so disk files never contain plaintext search tokens.
- Transactional writes with WAL mode, schema migrations, bounded retention, and automatic
  corruption quarantine + clean rebuild.
"""
from __future__ import annotations

import json
import logging
from pathlib import Path
import shutil
import sqlite3
import threading
import time
from typing import Any

from app_registry import ROOT
from memory.privacy import dpapi_decrypt, dpapi_encrypt

SCHEMA_VERSION = 1
DEFAULT_DB_PATH = ROOT / ".runtime" / "memory.db"

_SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS schema_meta (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS episodes (
    episode_id TEXT PRIMARY KEY,
    timestamp REAL NOT NULL,
    category TEXT NOT NULL,
    project_id TEXT NOT NULL DEFAULT '',
    success INTEGER NOT NULL DEFAULT 0,
    expires_at REAL,
    payload_enc BLOB NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_episodes_ts ON episodes(timestamp DESC);
CREATE INDEX IF NOT EXISTS idx_episodes_proj ON episodes(project_id, timestamp DESC);

CREATE TABLE IF NOT EXISTS semantic_memories (
    memory_id TEXT PRIMARY KEY,
    kind TEXT NOT NULL,
    scope TEXT NOT NULL DEFAULT 'global',
    key_hash TEXT NOT NULL,
    active INTEGER NOT NULL DEFAULT 1,
    updated_at REAL NOT NULL,
    payload_enc BLOB NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_semantic_scope ON semantic_memories(scope, active, updated_at DESC);

CREATE TABLE IF NOT EXISTS project_memories (
    project_id TEXT PRIMARY KEY,
    updated_at REAL NOT NULL,
    payload_enc BLOB NOT NULL
);

CREATE TABLE IF NOT EXISTS session_archive (
    session_id TEXT PRIMARY KEY,
    updated_at REAL NOT NULL,
    payload_enc BLOB NOT NULL
);
"""


class MemoryStorage:
    """Thread-safe SQLite + DPAPI encrypted persistent backend."""

    def __init__(
        self,
        db_path: Path | str | None = None,
        *,
        max_episodes: int = 500,
        max_semantic: int = 500,
        max_projects: int = 50,
    ):
        self.db_path = Path(db_path) if db_path is not None else DEFAULT_DB_PATH
        self.max_episodes = max(10, int(max_episodes))
        self.max_semantic = max(10, int(max_semantic))
        self.max_projects = max(5, int(max_projects))
        self._lock = threading.RLock()
        self._conn: sqlite3.Connection | None = None
        self.recovered_from_corruption = False
        self._ensure_ready()

    def _connect(self) -> sqlite3.Connection:
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(str(self.db_path), timeout=5.0, check_same_thread=False)
        try:
            conn.execute("PRAGMA journal_mode=WAL;")
            conn.execute("PRAGMA synchronous=NORMAL;")
            conn.execute("PRAGMA busy_timeout=5000;")
            conn.execute("PRAGMA foreign_keys=ON;")
            return conn
        except Exception:
            conn.close()
            raise

    def _quarantine_and_reset(self) -> None:
        self.close()
        if self.db_path.exists():
            stamp = int(time.time())
            backup = self.db_path.with_name(f"{self.db_path.name}.corrupt.{stamp}")
            try:
                shutil.move(str(self.db_path), str(backup))
            except OSError:
                try:
                    self.db_path.unlink(missing_ok=True)
                except OSError:
                    pass
        for suffix in ("-wal", "-shm"):
            sidecar = Path(str(self.db_path) + suffix)
            sidecar.unlink(missing_ok=True)
        self.recovered_from_corruption = True
        self._conn = self._connect()
        self._init_schema(self._conn)

    def _init_schema(self, conn: sqlite3.Connection) -> None:
        with conn:
            conn.executescript(_SCHEMA_SQL)
            row = conn.execute("SELECT value FROM schema_meta WHERE key = 'schema_version'").fetchone()
            if row is None:
                conn.execute(
                    "INSERT INTO schema_meta(key, value) VALUES ('schema_version', ?)",
                    (str(SCHEMA_VERSION),),
                )
            else:
                current = int(row[0])
                if current < SCHEMA_VERSION:
                    self._migrate(conn, current, SCHEMA_VERSION)

    def _migrate(self, conn: sqlite3.Connection, from_ver: int, to_ver: int) -> None:
        # Future schema migrations go here cleanly inside a transaction.
        conn.execute(
            "UPDATE schema_meta SET value = ? WHERE key = 'schema_version'",
            (str(to_ver),),
        )

    def _ensure_ready(self) -> sqlite3.Connection:
        with self._lock:
            if self._conn is not None:
                return self._conn
            conn: sqlite3.Connection | None = None
            try:
                conn = self._connect()
                check = conn.execute("PRAGMA quick_check;").fetchone()
                if not check or check[0] != "ok":
                    raise sqlite3.DatabaseError("SQLite integrity check failed.")
                self._init_schema(conn)
                self._conn = conn
                return conn
            except sqlite3.DatabaseError as exc:
                if conn is not None:
                    try:
                        conn.close()
                    except Exception:
                        pass
                logging.warning("Memory DB corruption detected (%s); quarantining and rebuilding.", type(exc).__name__)
                self._quarantine_and_reset()
                assert self._conn is not None
                return self._conn

    def _encrypt_json(self, obj: dict[str, Any], label: str) -> bytes:
        raw = json.dumps(obj, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        return dpapi_encrypt(raw, label=label)

    def _decrypt_json(self, blob: bytes) -> dict[str, Any] | None:
        try:
            raw = dpapi_decrypt(bytes(blob))
            data = json.loads(raw.decode("utf-8"))
            return data if isinstance(data, dict) else None
        except Exception:
            logging.warning("Could not decrypt a stored memory entry; skipping.")
            return None

    # ---- Episodes ----

    def save_episode(self, record: dict[str, Any]) -> None:
        with self._lock:
            blob = self._encrypt_json(record, "GWEN Episode")
            conn = self._ensure_ready()
            try:
                with conn:
                    conn.execute(
                        """
                        INSERT INTO episodes(episode_id, timestamp, category, project_id, success, expires_at, payload_enc)
                        VALUES (?, ?, ?, ?, ?, ?, ?)
                        ON CONFLICT(episode_id) DO UPDATE SET
                            timestamp=excluded.timestamp,
                            category=excluded.category,
                            project_id=excluded.project_id,
                            success=excluded.success,
                            expires_at=excluded.expires_at,
                            payload_enc=excluded.payload_enc
                        """,
                        (
                            record["episode_id"],
                            float(record.get("timestamp", time.time())),
                            str(record.get("category", "general")),
                            str(record.get("project_id", "")),
                            1 if record.get("success") else 0,
                            record.get("expires_at"),
                            sqlite3.Binary(blob),
                        ),
                    )
                    self._prune_episodes_locked(conn)
            except sqlite3.DatabaseError:
                self._quarantine_and_reset()
                self.save_episode(record)

    def _prune_episodes_locked(self, conn: sqlite3.Connection) -> None:
        now = time.time()
        conn.execute("DELETE FROM episodes WHERE expires_at IS NOT NULL AND expires_at < ?", (now,))
        conn.execute(
            """
            DELETE FROM episodes WHERE episode_id IN (
                SELECT episode_id FROM episodes ORDER BY timestamp DESC LIMIT -1 OFFSET ?
            )
            """,
            (self.max_episodes,),
        )

    def list_episodes(self, *, project_id: str | None = None, limit: int = 200) -> list[dict[str, Any]]:
        with self._lock:
            conn = self._ensure_ready()
            now = time.time()
            try:
                if project_id is not None:
                    rows = conn.execute(
                        """
                        SELECT payload_enc FROM episodes
                        WHERE project_id = ? AND (expires_at IS NULL OR expires_at >= ?)
                        ORDER BY timestamp DESC LIMIT ?
                        """,
                        (project_id, now, int(limit)),
                    ).fetchall()
                else:
                    rows = conn.execute(
                        """
                        SELECT payload_enc FROM episodes
                        WHERE expires_at IS NULL OR expires_at >= ?
                        ORDER BY timestamp DESC LIMIT ?
                        """,
                        (now, int(limit)),
                    ).fetchall()
            except sqlite3.DatabaseError:
                self._quarantine_and_reset()
                return []
            out: list[dict[str, Any]] = []
            for (blob,) in rows:
                item = self._decrypt_json(blob)
                if item is not None:
                    out.append(item)
            return out

    def delete_episode(self, episode_id: str) -> bool:
        with self._lock:
            conn = self._ensure_ready()
            with conn:
                cur = conn.execute("DELETE FROM episodes WHERE episode_id = ?", (episode_id,))
            return cur.rowcount > 0

    # ---- Semantic memories ----

    def save_semantic(self, record: dict[str, Any], key_hash: str) -> None:
        with self._lock:
            blob = self._encrypt_json(record, "GWEN Semantic")
            conn = self._ensure_ready()
            try:
                with conn:
                    conn.execute(
                        """
                        INSERT INTO semantic_memories(memory_id, kind, scope, key_hash, active, updated_at, payload_enc)
                        VALUES (?, ?, ?, ?, ?, ?, ?)
                        ON CONFLICT(memory_id) DO UPDATE SET
                            kind=excluded.kind,
                            scope=excluded.scope,
                            key_hash=excluded.key_hash,
                            active=excluded.active,
                            updated_at=excluded.updated_at,
                            payload_enc=excluded.payload_enc
                        """,
                        (
                            record["memory_id"],
                            str(record.get("kind", "fact")),
                            str(record.get("scope", "global")),
                            key_hash,
                            1 if record.get("active", True) else 0,
                            float(record.get("updated_at", time.time())),
                            sqlite3.Binary(blob),
                        ),
                    )
                    conn.execute(
                        """
                        DELETE FROM semantic_memories WHERE memory_id IN (
                            SELECT memory_id FROM semantic_memories ORDER BY updated_at DESC LIMIT -1 OFFSET ?
                        )
                        """,
                        (self.max_semantic,),
                    )
            except sqlite3.DatabaseError:
                self._quarantine_and_reset()
                self.save_semantic(record, key_hash)

    def list_semantic(self, *, active_only: bool = True) -> list[dict[str, Any]]:
        with self._lock:
            conn = self._ensure_ready()
            try:
                sql = (
                    "SELECT payload_enc FROM semantic_memories WHERE active = 1 ORDER BY updated_at DESC"
                    if active_only
                    else "SELECT payload_enc FROM semantic_memories ORDER BY updated_at DESC"
                )
                rows = conn.execute(sql).fetchall()
            except sqlite3.DatabaseError:
                self._quarantine_and_reset()
                return []
            out: list[dict[str, Any]] = []
            for (blob,) in rows:
                item = self._decrypt_json(blob)
                if item is not None:
                    out.append(item)
            return out

    def delete_semantic(self, memory_id: str) -> bool:
        with self._lock:
            conn = self._ensure_ready()
            with conn:
                cur = conn.execute("DELETE FROM semantic_memories WHERE memory_id = ?", (memory_id,))
            return cur.rowcount > 0

    # ---- Project memories ----

    def save_project(self, record: dict[str, Any]) -> None:
        with self._lock:
            blob = self._encrypt_json(record, "GWEN Project")
            conn = self._ensure_ready()
            try:
                with conn:
                    conn.execute(
                        """
                        INSERT INTO project_memories(project_id, updated_at, payload_enc)
                        VALUES (?, ?, ?)
                        ON CONFLICT(project_id) DO UPDATE SET
                            updated_at=excluded.updated_at,
                            payload_enc=excluded.payload_enc
                        """,
                        (
                            record["project_id"],
                            float(record.get("updated_at", time.time())),
                            sqlite3.Binary(blob),
                        ),
                    )
                    conn.execute(
                        """
                        DELETE FROM project_memories WHERE project_id IN (
                            SELECT project_id FROM project_memories ORDER BY updated_at DESC LIMIT -1 OFFSET ?
                        )
                        """,
                        (self.max_projects,),
                    )
            except sqlite3.DatabaseError:
                self._quarantine_and_reset()
                self.save_project(record)

    def load_project(self, project_id: str) -> dict[str, Any] | None:
        with self._lock:
            conn = self._ensure_ready()
            try:
                row = conn.execute(
                    "SELECT payload_enc FROM project_memories WHERE project_id = ?",
                    (project_id,),
                ).fetchone()
            except sqlite3.DatabaseError:
                self._quarantine_and_reset()
                return None
            return self._decrypt_json(row[0]) if row else None

    def list_projects(self) -> list[dict[str, Any]]:
        with self._lock:
            conn = self._ensure_ready()
            try:
                rows = conn.execute(
                    "SELECT payload_enc FROM project_memories ORDER BY updated_at DESC"
                ).fetchall()
            except sqlite3.DatabaseError:
                self._quarantine_and_reset()
                return []
            out: list[dict[str, Any]] = []
            for (blob,) in rows:
                item = self._decrypt_json(blob)
                if item is not None:
                    out.append(item)
            return out

    def delete_project(self, project_id: str) -> bool:
        with self._lock:
            conn = self._ensure_ready()
            with conn:
                cur = conn.execute("DELETE FROM project_memories WHERE project_id = ?", (project_id,))
            return cur.rowcount > 0

    # ---- Optional opt-in session persistence ----

    def save_session_snapshot(self, session_id: str, payload: dict[str, Any]) -> None:
        with self._lock:
            blob = self._encrypt_json(payload, "GWEN Session")
            conn = self._ensure_ready()
            with conn:
                conn.execute(
                    """
                    INSERT INTO session_archive(session_id, updated_at, payload_enc)
                    VALUES (?, ?, ?)
                    ON CONFLICT(session_id) DO UPDATE SET
                        updated_at=excluded.updated_at,
                        payload_enc=excluded.payload_enc
                    """,
                    (session_id, time.time(), sqlite3.Binary(blob)),
                )

    def clear_all_persistent(self) -> None:
        with self._lock:
            conn = self._ensure_ready()
            with conn:
                conn.execute("DELETE FROM episodes")
                conn.execute("DELETE FROM semantic_memories")
                conn.execute("DELETE FROM project_memories")
                conn.execute("DELETE FROM session_archive")

    def stats(self) -> dict[str, Any]:
        with self._lock:
            conn = self._ensure_ready()
            ep_count = conn.execute("SELECT COUNT(*) FROM episodes").fetchone()[0]
            sem_count = conn.execute("SELECT COUNT(*) FROM semantic_memories WHERE active = 1").fetchone()[0]
            proj_count = conn.execute("SELECT COUNT(*) FROM project_memories").fetchone()[0]
            size_bytes = self.db_path.stat().st_size if self.db_path.exists() else 0
            return {
                "db_path": str(self.db_path),
                "schema_version": SCHEMA_VERSION,
                "episodes": ep_count,
                "semantic_active": sem_count,
                "projects": proj_count,
                "size_bytes": size_bytes,
                "recovered_from_corruption": self.recovered_from_corruption,
            }

    def close(self) -> None:
        with self._lock:
            if self._conn is not None:
                try:
                    self._conn.close()
                except Exception:
                    pass
                self._conn = None


class EphemeralFTSIndex:
    """In-memory SQLite FTS5 index (never touches disk, zero plaintext persistence)."""

    def __init__(self):
        self._lock = threading.RLock()
        self._conn = sqlite3.connect(":memory:", check_same_thread=False)
        self._conn.execute(
            "CREATE VIRTUAL TABLE docs USING fts5(doc_id UNINDEXED, kind UNINDEXED, scope UNINDEXED, content)"
        )

    def rebuild(self, entries: list[tuple[str, str, str, str]]) -> None:
        with self._lock:
            with self._conn:
                self._conn.execute("DELETE FROM docs")
                if entries:
                    self._conn.executemany(
                        "INSERT INTO docs(doc_id, kind, scope, content) VALUES (?, ?, ?, ?)",
                        entries,
                    )

    def search(self, query: str, *, kind: str | None = None, scope: str | None = None, limit: int = 8) -> list[tuple[str, float]]:
        tokens = [t for t in _fts_tokens(query) if len(t) >= 2]
        if not tokens:
            return []
        fts_query = " OR ".join(f'"{t}"' for t in tokens[:10])
        with self._lock:
            sql = "SELECT doc_id, bm25(docs) AS rank FROM docs WHERE docs MATCH ?"
            params: list[Any] = [fts_query]
            if kind is not None:
                sql += " AND kind = ?"
                params.append(kind)
            if scope is not None:
                sql += " AND scope = ?"
                params.append(scope)
            sql += " ORDER BY rank LIMIT ?"
            params.append(int(limit))
            try:
                rows = self._conn.execute(sql, params).fetchall()
            except sqlite3.OperationalError:
                return []
            return [(str(r[0]), float(r[1])) for r in rows]

    def close(self) -> None:
        with self._lock:
            try:
                self._conn.close()
            except Exception:
                pass


def _fts_tokens(text: str) -> list[str]:
    import re
    stop = {
        "the", "and", "for", "that", "this", "with", "from", "have", "what", "when",
        "where", "which", "about", "into", "your", "please", "gwen", "hey", "can", "you",
    }
    words = re.findall(r"[A-Za-z0-9_]+", (text or "").lower())
    out: list[str] = []
    seen: set[str] = set()
    for w in words:
        if w not in stop and w not in seen:
            seen.add(w)
            out.append(w)
    return out
