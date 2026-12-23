"""
Folder Registry - SQLite-based registry of indexed folders.
Manages multiple watched folders with enable/disable, status tracking.
"""

import sqlite3
import threading
from pathlib import Path
from typing import Optional, List, Dict
from contextlib import contextmanager
import time
import logging

logger = logging.getLogger(__name__)


class FolderRegistry:
    def __init__(self, db_path: Path):
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._init_db()

    @contextmanager
    def _conn(self):
        conn = sqlite3.connect(self.db_path, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        try:
            yield conn
        finally:
            conn.close()

    def _init_db(self):
        with self._conn() as conn:
            conn.execute("""
                CREATE TABLE IF NOT EXISTS folders (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    path TEXT UNIQUE NOT NULL,
                    name TEXT NOT NULL,
                    enabled INTEGER DEFAULT 1,
                    last_indexed_at REAL,
                    file_count INTEGER DEFAULT 0,
                    status TEXT DEFAULT 'idle',
                    error_message TEXT,
                    created_at REAL NOT NULL
                )
            """)
            conn.commit()

    def add_folder(self, path: str, name: Optional[str] = None) -> int:
        path = str(Path(path).resolve())
        name = name or Path(path).name
        now = time.time()

        with self._lock, self._conn() as conn:
            cursor = conn.execute("""
                INSERT OR IGNORE INTO folders (path, name, enabled, created_at)
                VALUES (?, ?, 1, ?)
            """, (path, name, now))
            if cursor.rowcount == 0:
                # Already exists, get existing ID
                row = conn.execute("SELECT id FROM folders WHERE path = ?", (path,)).fetchone()
                folder_id = row["id"]
                # Update name if provided
                if name:
                    conn.execute("UPDATE folders SET name = ? WHERE id = ?", (name, folder_id))
            else:
                folder_id = cursor.lastrowid
            conn.commit()
            return folder_id

    def remove_folder(self, folder_id: int):
        with self._lock, self._conn() as conn:
            conn.execute("DELETE FROM folders WHERE id = ?", (folder_id,))
            conn.commit()

    def update_folder_path(self, folder_id: int, new_path: str):
        new_path = str(Path(new_path).resolve())
        with self._lock, self._conn() as conn:
            conn.execute("UPDATE folders SET path = ? WHERE id = ?", (new_path, folder_id))
            conn.commit()

    def set_enabled(self, folder_id: int, enabled: bool):
        with self._lock, self._conn() as conn:
            conn.execute("UPDATE folders SET enabled = ? WHERE id = ?", (1 if enabled else 0, folder_id))
            conn.commit()

    def update_status(self, folder_id: int, status: str, error_message: Optional[str] = None, file_count: Optional[int] = None):
        with self._lock, self._conn() as conn:
            if error_message is not None and file_count is not None:
                conn.execute("""
                    UPDATE folders SET status = ?, error_message = ?, file_count = ?, last_indexed_at = ?
                    WHERE id = ?
                """, (status, error_message, file_count, time.time(), folder_id))
            elif error_message is not None:
                conn.execute("UPDATE folders SET status = ?, error_message = ? WHERE id = ?", (status, error_message, folder_id))
            elif file_count is not None:
                conn.execute("UPDATE folders SET status = ?, file_count = ?, last_indexed_at = ? WHERE id = ?", (status, file_count, time.time(), folder_id))
            else:
                conn.execute("UPDATE folders SET status = ? WHERE id = ?", (status, folder_id))
            conn.commit()

    def get_folder(self, folder_id: int) -> Optional[Dict]:
        with self._conn() as conn:
            row = conn.execute("SELECT * FROM folders WHERE id = ?", (folder_id,)).fetchone()
            return dict(row) if row else None

    def get_folder_by_path(self, path: str) -> Optional[Dict]:
        path = str(Path(path).resolve())
        with self._conn() as conn:
            row = conn.execute("SELECT * FROM folders WHERE path = ?", (path,)).fetchone()
            return dict(row) if row else None

    def get_all(self) -> List[Dict]:
        with self._conn() as conn:
            rows = conn.execute("SELECT * FROM folders ORDER BY created_at").fetchall()
            return [dict(r) for r in rows]

    def get_enabled(self) -> List[Dict]:
        with self._conn() as conn:
            rows = conn.execute("SELECT * FROM folders WHERE enabled = 1 ORDER BY created_at").fetchall()
            return [dict(r) for r in rows]

    def get_stats(self) -> Dict:
        with self._conn() as conn:
            row = conn.execute("""
                SELECT COUNT(*) as total, SUM(CASE WHEN enabled = 1 THEN 1 ELSE 0 END) as enabled,
                       SUM(file_count) as total_files
                FROM folders
            """).fetchone()
            return dict(row) if row else {"total": 0, "enabled": 0, "total_files": 0}

    def close(self):
        pass
