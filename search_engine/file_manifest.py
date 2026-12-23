"""
File Manifest - SQLite-based persistent record of all indexed files.
Tracks: file_path, doc_id, mtime, size, chunks_count, indexed_at, folder_id
"""

import sqlite3
import os
import re
import uuid
import threading
from pathlib import Path
from typing import Optional, List, Dict, Set, Tuple
from contextlib import contextmanager
import logging

logger = logging.getLogger(__name__)


class FileManifest:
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
                CREATE TABLE IF NOT EXISTS files (
                    file_path TEXT PRIMARY KEY,
                    folder_id INTEGER NOT NULL,
                    doc_id TEXT NOT NULL,
                    mtime REAL NOT NULL,
                    size INTEGER NOT NULL,
                    chunks_count INTEGER NOT NULL DEFAULT 0,
                    indexed_at REAL NOT NULL
                )
            """)
            conn.execute("""
                CREATE INDEX IF NOT EXISTS idx_files_folder ON files(folder_id)
            """)
            conn.execute("""
                CREATE INDEX IF NOT EXISTS idx_files_mtime ON files(mtime)
            """)
            conn.execute("CREATE TABLE IF NOT EXISTS pending (folder_id INTEGER, path TEXT, token TEXT, PRIMARY KEY(folder_id,path))")
            conn.execute("CREATE INDEX IF NOT EXISTS pending_token ON pending(token)")
            conn.execute("CREATE TABLE IF NOT EXISTS passages (path TEXT, chunk_id TEXT)")
            conn.execute("CREATE INDEX IF NOT EXISTS passages_path ON passages(path)")
            try:
                conn.execute("CREATE VIRTUAL TABLE IF NOT EXISTS lexical USING fts5(filename, body)")
                self.fts = True
            except sqlite3.OperationalError as exc:
                if "no such module" not in str(exc):
                    raise
                self.fts = False
            conn.commit()

    def enqueue(self, folder_id, paths):
        with self._lock, self._conn() as conn:
            conn.executemany("INSERT OR REPLACE INTO pending VALUES (?, ?, ?)",
                             [(folder_id, path, uuid.uuid4().hex) for path in paths])
            conn.commit()

    def pending(self, folder_id):
        with self._conn() as conn:
            return dict(conn.execute("SELECT path, token FROM pending WHERE folder_id=?", (folder_id,)))

    def acknowledge(self, token):
        with self._lock, self._conn() as conn:
            conn.execute("DELETE FROM pending WHERE token=?", (token,))
            conn.commit()

    def _remove_passages(self, conn, path):
        if self.fts:
            conn.execute("DELETE FROM lexical WHERE rowid IN (SELECT rowid FROM passages WHERE path=?)", (path,))
            conn.execute("DELETE FROM passages WHERE path=?", (path,))

    def upsert(self, file_path, folder_id, doc_id, mtime, size, chunks_count, indexed_at, chunks=()):
        with self._lock, self._conn() as conn:
            self._remove_passages(conn, file_path)
            conn.execute("""
                INSERT OR REPLACE INTO files (file_path, folder_id, doc_id, mtime, size, chunks_count, indexed_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
            """, (file_path, folder_id, doc_id, mtime, size, chunks_count, indexed_at))
            if self.fts:
                for i, chunk in enumerate(chunks):
                    row = conn.execute("INSERT INTO passages VALUES (?, ?)", (file_path, f"{doc_id}_chunk_{i}"))
                    conn.execute("INSERT INTO lexical(rowid, filename, body) VALUES (?,?,?)",
                                 (row.lastrowid, os.path.basename(file_path), chunk))
            conn.commit()

    def lexical_hits(self, query, limit):
        terms = re.findall(r"[^\W_]+", query)[:24]
        if not self.fts or not terms:
            return []
        expression = " AND ".join(f'"{term}"' for term in terms)
        with self._conn() as conn:
            rows = conn.execute("""
                SELECT p.chunk_id FROM lexical JOIN passages p ON p.rowid=lexical.rowid
                WHERE lexical MATCH ? ORDER BY bm25(lexical, 5, 1) LIMIT ?
            """, (expression, limit))
            return [row[0] for row in rows]

    def revisions(self, paths):
        with self._conn() as conn:
            result = {}
            for start in range(0, len(paths), 500):
                batch = paths[start:start+500]
                placeholders = ",".join("?" for _ in batch)
                result.update(conn.execute(f"SELECT file_path, doc_id FROM files WHERE file_path IN ({placeholders})", batch))
            return result

    def delete(self, file_path):
        with self._lock, self._conn() as conn:
            self._remove_passages(conn, file_path)
            conn.execute("DELETE FROM files WHERE file_path = ?", (file_path,))
            conn.commit()

    def delete_by_folder(self, folder_id):
        with self._lock, self._conn() as conn:
            for row in conn.execute("SELECT file_path FROM files WHERE folder_id=?", (folder_id,)):
                self._remove_passages(conn, row[0])
            conn.execute("DELETE FROM pending WHERE folder_id=?", (folder_id,))
            conn.execute("DELETE FROM files WHERE folder_id = ?", (folder_id,))
            conn.commit()

    def get(self, file_path: str) -> Optional[Dict]:
        with self._conn() as conn:
            row = conn.execute("SELECT * FROM files WHERE file_path = ?", (file_path,)).fetchone()
            return dict(row) if row else None

    def get_all(self, folder_id: Optional[int] = None) -> List[Dict]:
        with self._conn() as conn:
            if folder_id is not None:
                rows = conn.execute("SELECT * FROM files WHERE folder_id = ?", (folder_id,)).fetchall()
            else:
                rows = conn.execute("SELECT * FROM files").fetchall()
            return [dict(r) for r in rows]

    def get_paths(self, folder_id: Optional[int] = None) -> Set[str]:
        with self._conn() as conn:
            if folder_id is not None:
                rows = conn.execute("SELECT file_path FROM files WHERE folder_id = ?", (folder_id,)).fetchall()
            else:
                rows = conn.execute("SELECT file_path FROM files").fetchall()
            return {r["file_path"] for r in rows}

    def get_modified_files(self, folder_id: int, current_files: Dict[str, float]) -> List[str]:
        """Return files where mtime differs from manifest."""
        with self._conn() as conn:
            rows = conn.execute("SELECT file_path, mtime FROM files WHERE folder_id = ?", (folder_id,)).fetchall()

        modified = []
        for row in rows:
            path = row["file_path"]
            if path in current_files and current_files[path] != row["mtime"]:
                modified.append(path)
        return modified

    def get_missing_files(self, folder_id: int, current_files: Set[str]) -> List[str]:
        """Return files in manifest but not on disk."""
        stored = self.get_paths(folder_id)
        return list(stored - current_files)

    def get_stats(self, folder_id: Optional[int] = None) -> Dict:
        with self._conn() as conn:
            if folder_id is not None:
                row = conn.execute("""
                    SELECT COUNT(*) as count, SUM(chunks_count) as total_chunks,
                           SUM(size) as total_size
                    FROM files WHERE folder_id = ?
                """, (folder_id,)).fetchone()
            else:
                row = conn.execute("""
                    SELECT COUNT(*) as count, SUM(chunks_count) as total_chunks,
                           SUM(size) as total_size
                    FROM files
                """).fetchone()
            return dict(row) if row else {"count": 0, "total_chunks": 0, "total_size": 0}

    def close(self):
        pass  # SQLite connections are per-operation
