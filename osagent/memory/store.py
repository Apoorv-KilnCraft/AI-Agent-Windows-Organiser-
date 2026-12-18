from __future__ import annotations

import json
import sqlite3
import threading
from pathlib import Path

from osagent.models import FileRecord, PlannedAction
from osagent.models import SystemSnapshot


SCHEMA = """
CREATE TABLE IF NOT EXISTS preferences (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS folder_mappings (
    category TEXT PRIMARY KEY,
    destination TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS ignored_paths (
    path TEXT PRIMARY KEY
);
CREATE TABLE IF NOT EXISTS action_history (
    action_id TEXT PRIMARY KEY,
    action TEXT NOT NULL,
    target TEXT NOT NULL,
    destination TEXT,
    reason TEXT NOT NULL,
    confidence REAL NOT NULL,
    requires_approval INTEGER NOT NULL,
    status TEXT NOT NULL,
    metadata_json TEXT NOT NULL,
    created_at TEXT DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS approvals (
    action_id TEXT PRIMARY KEY,
    approved_at TEXT DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS file_metadata_cache (
    path TEXT PRIMARY KEY,
    size INTEGER NOT NULL,
    modified_time REAL NOT NULL,
    accessed_time REAL NOT NULL,
    created_time REAL NOT NULL,
    name TEXT NOT NULL,
    extension TEXT NOT NULL,
    mime_type TEXT,
    category TEXT,
    sha256 TEXT
);
CREATE TABLE IF NOT EXISTS system_snapshots (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    cpu_percent REAL NOT NULL,
    memory_percent REAL NOT NULL,
    disk_percent REAL NOT NULL,
    disk_free_bytes INTEGER NOT NULL,
    temp_dir_size_bytes INTEGER NOT NULL,
    duplicate_groups INTEGER NOT NULL DEFAULT 0,
    duplicate_bytes INTEGER NOT NULL DEFAULT 0,
    pressure_level TEXT NOT NULL,
    created_at TEXT DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS feedback_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    event_type TEXT NOT NULL,
    action_id TEXT,
    target TEXT,
    category TEXT,
    destination TEXT,
    created_at TEXT DEFAULT CURRENT_TIMESTAMP
);
"""


class MemoryStore:
    def __init__(self, db_path: str) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self.conn = sqlite3.connect(self.db_path, check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        self.conn.executescript(SCHEMA)
        self.conn.commit()

    def close(self) -> None:
        with self._lock:
            self.conn.close()

    def set_folder_mapping(self, category: str, destination: str) -> None:
        with self._lock:
            self.conn.execute(
                "INSERT INTO folder_mappings(category, destination) VALUES(?, ?) "
                "ON CONFLICT(category) DO UPDATE SET destination = excluded.destination",
                (category, destination),
            )
            self.conn.commit()

    def get_folder_mapping(self, category: str) -> str | None:
        with self._lock:
            row = self.conn.execute(
                "SELECT destination FROM folder_mappings WHERE category = ?",
                (category,),
            ).fetchone()
        return None if row is None else str(row["destination"])

    def add_ignored_path(self, path: str) -> None:
        with self._lock:
            self.conn.execute("INSERT OR IGNORE INTO ignored_paths(path) VALUES(?)", (path,))
            self.conn.commit()

    def list_ignored_paths(self) -> list[str]:
        with self._lock:
            rows = self.conn.execute("SELECT path FROM ignored_paths").fetchall()
        return [str(row["path"]) for row in rows]

    def record_action(self, action: PlannedAction) -> None:
        with self._lock:
            self.conn.execute(
                """
                INSERT OR REPLACE INTO action_history(
                    action_id, action, target, destination, reason, confidence,
                    requires_approval, status, metadata_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    action.action_id,
                    action.action,
                    action.target,
                    action.destination,
                    action.reason,
                    action.confidence,
                    int(action.requires_approval),
                    action.status,
                    action.metadata_json,
                ),
            )
            self.conn.commit()

    def update_action_status(self, action_id: str, status: str) -> None:
        with self._lock:
            self.conn.execute(
                "UPDATE action_history SET status = ? WHERE action_id = ?",
                (status, action_id),
            )
            self.conn.commit()

    def complete_move_action(self, action_id: str, destination: str) -> None:
        with self._lock:
            self.conn.execute(
                "UPDATE action_history SET status = 'completed', destination = ? WHERE action_id = ?",
                (destination, action_id),
            )
            self.conn.commit()

    def approve_action(self, action_id: str) -> None:
        with self._lock:
            self.conn.execute("INSERT OR REPLACE INTO approvals(action_id) VALUES(?)", (action_id,))
            self.conn.commit()
        self.update_action_status(action_id, "approved")

    def is_action_approved(self, action_id: str) -> bool:
        with self._lock:
            row = self.conn.execute("SELECT 1 FROM approvals WHERE action_id = ?", (action_id,)).fetchone()
        return row is not None

    def get_action(self, action_id: str) -> PlannedAction | None:
        with self._lock:
            row = self.conn.execute(
                "SELECT * FROM action_history WHERE action_id = ?",
                (action_id,),
            ).fetchone()
        if row is None:
            return None
        return PlannedAction(
            action_id=str(row["action_id"]),
            action=str(row["action"]),
            target=str(row["target"]),
            destination=None if row["destination"] is None else str(row["destination"]),
            reason=str(row["reason"]),
            confidence=float(row["confidence"]),
            requires_approval=bool(row["requires_approval"]),
            status=str(row["status"]),
            metadata_json=str(row["metadata_json"]),
        )

    def list_pending_actions(self) -> list[PlannedAction]:
        with self._lock:
            rows = self.conn.execute(
                "SELECT * FROM action_history WHERE status IN ('pending', 'proposed', 'approved') "
                "ORDER BY created_at ASC"
            ).fetchall()
        return [
            PlannedAction(
                action_id=str(row["action_id"]),
                action=str(row["action"]),
                target=str(row["target"]),
                destination=None if row["destination"] is None else str(row["destination"]),
                reason=str(row["reason"]),
                confidence=float(row["confidence"]),
                requires_approval=bool(row["requires_approval"]),
                status=str(row["status"]),
                metadata_json=str(row["metadata_json"]),
            )
            for row in rows
        ]

    def set_preference(self, key: str, value: dict | list | str | int | float | bool) -> None:
        with self._lock:
            self.conn.execute(
                "INSERT INTO preferences(key, value) VALUES(?, ?) "
                "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                (key, json.dumps(value)),
            )
            self.conn.commit()

    def get_preference(self, key: str) -> object | None:
        with self._lock:
            row = self.conn.execute("SELECT value FROM preferences WHERE key = ?", (key,)).fetchone()
        return None if row is None else json.loads(str(row["value"]))

    def get_cached_file_record(
        self,
        path: str,
        *,
        size: int,
        modified_time: float,
        accessed_time: float,
        created_time: float,
    ) -> FileRecord | None:
        with self._lock:
            row = self.conn.execute(
                """
                SELECT * FROM file_metadata_cache
                WHERE path = ? AND size = ? AND modified_time = ? AND accessed_time = ? AND created_time = ?
                """,
                (path, size, modified_time, accessed_time, created_time),
            ).fetchone()
        if row is None:
            return None
        return FileRecord(
            path=str(row["path"]),
            name=str(row["name"]),
            extension=str(row["extension"]),
            size=int(row["size"]),
            modified_time=float(row["modified_time"]),
            accessed_time=float(row["accessed_time"]),
            created_time=float(row["created_time"]),
            mime_type=None if row["mime_type"] is None else str(row["mime_type"]),
            category=None if row["category"] is None else str(row["category"]),
            sha256=None if row["sha256"] is None else str(row["sha256"]),
        )

    def upsert_file_record(self, record: FileRecord) -> None:
        with self._lock:
            self.conn.execute(
                """
                INSERT INTO file_metadata_cache(
                    path, size, modified_time, accessed_time, created_time,
                    name, extension, mime_type, category, sha256
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(path) DO UPDATE SET
                    size = excluded.size,
                    modified_time = excluded.modified_time,
                    accessed_time = excluded.accessed_time,
                    created_time = excluded.created_time,
                    name = excluded.name,
                    extension = excluded.extension,
                    mime_type = excluded.mime_type,
                    category = excluded.category,
                    sha256 = excluded.sha256
                """,
                (
                    record.path,
                    record.size,
                    record.modified_time,
                    record.accessed_time,
                    record.created_time,
                    record.name,
                    record.extension,
                    record.mime_type,
                    record.category,
                    record.sha256,
                ),
            )

    def purge_missing_cached_paths(self, live_paths: list[str]) -> None:
        if not live_paths:
            with self._lock:
                self.conn.execute("DELETE FROM file_metadata_cache")
                self.conn.commit()
            return
        placeholders = ", ".join("?" for _ in live_paths)
        with self._lock:
            self.conn.execute(
                f"DELETE FROM file_metadata_cache WHERE path NOT IN ({placeholders})",
                tuple(live_paths),
            )
            self.conn.commit()

    def commit(self) -> None:
        with self._lock:
            self.conn.commit()

    def record_snapshot(self, snapshot: SystemSnapshot) -> None:
        with self._lock:
            self.conn.execute(
                """
                INSERT INTO system_snapshots(
                    cpu_percent, memory_percent, disk_percent, disk_free_bytes,
                    temp_dir_size_bytes, duplicate_groups, duplicate_bytes, pressure_level
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    snapshot.cpu_percent,
                    snapshot.memory_percent,
                    snapshot.disk_percent,
                    snapshot.disk_free_bytes,
                    snapshot.temp_dir_size_bytes,
                    snapshot.duplicate_groups,
                    snapshot.duplicate_bytes,
                    snapshot.pressure_level,
                ),
            )
            self.conn.commit()

    def recent_snapshots(self, limit: int = 24) -> list[dict[str, object]]:
        with self._lock:
            rows = self.conn.execute(
                "SELECT * FROM system_snapshots ORDER BY created_at DESC, id DESC LIMIT ?",
                (limit,),
            ).fetchall()
        return [dict(row) for row in rows]

    def record_feedback(
        self,
        event_type: str,
        *,
        action_id: str | None = None,
        target: str | None = None,
        category: str | None = None,
        destination: str | None = None,
    ) -> None:
        with self._lock:
            self.conn.execute(
                """
                INSERT INTO feedback_events(event_type, action_id, target, category, destination)
                VALUES (?, ?, ?, ?, ?)
                """,
                (event_type, action_id, target, category, destination),
            )
            self.conn.commit()

    def feedback_summary(self) -> dict[str, int]:
        with self._lock:
            rows = self.conn.execute(
                "SELECT event_type, COUNT(*) AS total FROM feedback_events GROUP BY event_type"
            ).fetchall()
        return {str(row["event_type"]): int(row["total"]) for row in rows}

    def learned_destination(self, category: str) -> str | None:
        with self._lock:
            row = self.conn.execute(
                """
                SELECT destination, COUNT(*) AS total
                FROM feedback_events
                WHERE event_type = 'approve' AND category = ? AND destination IS NOT NULL
                GROUP BY destination
                ORDER BY total DESC
                LIMIT 1
                """,
                (category,),
            ).fetchone()
        return None if row is None else str(row["destination"])

    def recent_completed_moves(self, limit: int = 20) -> list[dict[str, object]]:
        with self._lock:
            rows = self.conn.execute(
                """
                SELECT action_id, action, target, destination, status, created_at, metadata_json
                FROM action_history
                WHERE action = 'move_file' AND status = 'completed'
                ORDER BY created_at DESC
                LIMIT ?
                """,
                (limit,),
            ).fetchall()
        return [dict(row) for row in rows]

    def completed_move_by_action_id(self, action_id: str) -> dict[str, object] | None:
        with self._lock:
            row = self.conn.execute(
                """
                SELECT action_id, action, target, destination, status, created_at, metadata_json
                FROM action_history
                WHERE action_id = ? AND action = 'move_file'
                """,
                (action_id,),
            ).fetchone()
        return None if row is None else dict(row)
