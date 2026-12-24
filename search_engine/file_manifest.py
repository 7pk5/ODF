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
OVERVIEW_STOPWORDS = set(
    "a an and are as at be by can do does for from how in is it of on or the to what when where which who with using via one".split()
)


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
                    indexed_at REAL NOT NULL,
                    index_version INTEGER NOT NULL DEFAULT 1
                )
            """)
            if "index_version" not in {row[1] for row in conn.execute("PRAGMA table_info(files)")}:
                conn.execute("ALTER TABLE files ADD COLUMN index_version INTEGER NOT NULL DEFAULT 1")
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
                overview_exists = conn.execute(
                    "SELECT 1 FROM sqlite_master WHERE type='table' AND name='overview'"
                ).fetchone() is not None
                conn.execute("CREATE VIRTUAL TABLE IF NOT EXISTS overview USING "
                             "fts5(file_path UNINDEXED, doc_id UNINDEXED, lead, later)")
                self.overview_available = True
                if not overview_exists:
                    # Upgrade existing indexes from text already saved locally.
                    for path, doc_id in conn.execute("SELECT file_path, doc_id FROM files"):
                        first = []
                        for index in (0, 1):
                            row = conn.execute("""
                                SELECT l.body FROM passages p JOIN lexical l ON l.rowid=p.rowid
                                WHERE p.path=? AND p.chunk_id=?
                            """, (path, f"{doc_id}_chunk_{index}")).fetchone()
                            first.append(row[0] if row else "")
                        if any(first):
                            conn.execute("INSERT INTO overview VALUES (?,?,?,?)",
                                         (path, doc_id, first[0], first[1]))
            except sqlite3.OperationalError as exc:
                if "no such module" not in str(exc):
                    raise
                self.fts = False
                self.overview_available = False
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
            if self.overview_available:
                conn.execute("DELETE FROM overview WHERE file_path=?", (path,))
            conn.execute("DELETE FROM lexical WHERE rowid IN (SELECT rowid FROM passages WHERE path=?)", (path,))
            conn.execute("DELETE FROM passages WHERE path=?", (path,))

    def upsert(self, file_path, folder_id, doc_id, mtime, size, chunks_count, indexed_at,
               chunks=(), index_version=1):
        with self._lock, self._conn() as conn:
            self._remove_passages(conn, file_path)
            conn.execute("""
                INSERT OR REPLACE INTO files (file_path, folder_id, doc_id, mtime, size, chunks_count, indexed_at, index_version)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """, (file_path, folder_id, doc_id, mtime, size, chunks_count, indexed_at, index_version))
            if self.fts:
                for i, chunk in enumerate(chunks):
                    row = conn.execute("INSERT INTO passages VALUES (?, ?)", (file_path, f"{doc_id}_chunk_{i}"))
                    conn.execute("INSERT INTO lexical(rowid, filename, body) VALUES (?,?,?)",
                                 (row.lastrowid, os.path.basename(file_path), chunk))
                if self.overview_available and chunks:
                    conn.execute("INSERT INTO overview VALUES (?,?,?,?)",
                                 (file_path, doc_id, chunks[0], chunks[1] if len(chunks) > 1 else ""))
            conn.commit()

    def overview_ranks(self, query, limit=10):
        """Rank files by ODF's stored opening text; does not accept new files."""
        if not self.overview_available:
            return []
        terms = [term for term in re.findall(r"[^\W_]+", query.casefold())
                 if term not in OVERVIEW_STOPWORDS and len(term) > 1]
        if not terms:
            return []
        expression = " OR ".join(f'"{term}"' for term in dict.fromkeys(terms[:20]))
        try:
            with self._conn() as conn:
                return [row[0] for row in conn.execute("""
                    SELECT file_path FROM overview WHERE overview MATCH ?
                    ORDER BY bm25(overview, 0, 0, 1, 1) LIMIT ?
                """, (expression, limit))]
        except sqlite3.Error:
            logger.exception("Opening-text search unavailable")
            return []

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

    def matching_filename(self, filename, limit=10):
        """Find exact names for explicit filename searches, case insensitively."""
        matches = []
        needle = filename.casefold()
        with self._conn() as conn:
            for path, doc_id in conn.execute("SELECT file_path, doc_id FROM files ORDER BY file_path"):
                if os.path.basename(path).casefold() == needle:
                    matches.append((path, doc_id))
                    if len(matches) >= limit:
                        break
        return matches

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
