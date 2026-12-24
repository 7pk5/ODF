"""
Incremental Indexer - Orchestrates file scanning, diffing, and vector updates.
Coordinates FileIndexer, VectorSearch, FileManifest, and FolderRegistry.
"""

import hashlib
import os
import time
import threading
from typing import Dict, List, Set, Optional, Callable, Generator, Any
import logging

from .file_indexer import FileIndexer, DOCUMENT_EXTENSIONS
from .vector_search import VectorSearch
from .file_manifest import FileManifest
from .folder_registry import FolderRegistry

logger = logging.getLogger(__name__)
CODE_INDEX_VERSION = 2


class IncrementalIndexer:
    def __init__(
        self,
        vector_search: VectorSearch,
        file_indexer: FileIndexer,
        manifest: FileManifest,
        folder_registry: FolderRegistry,
    ):
        self.vector_search = vector_search
        self.file_indexer = file_indexer
        self.manifest = manifest
        self.folder_registry = folder_registry
        self.vector_search.manifest = manifest
        self.vector_search.folder_registry = folder_registry
        self._writer = threading.Lock()
        self.batch_size = min(64, 8 * file_indexer.workers)
        self._lock = threading.RLock()
        self._indexing = False
        self._cancel = False

    def index_folder(
        self,
        folder_id: int,
        progress_callback: Optional[Callable[[int, int, str], None]] = None,
    ) -> Dict[str, int]:
        """Index a single folder: scan, diff, process changes."""
        with self._lock:
            if self._indexing:
                return {"error": "Already indexing"}
            self._indexing = True
            self._cancel = False

        self._writer.acquire()
        try:
            folder = self.folder_registry.get_folder(folder_id)
            if not folder or not folder["enabled"]:
                return {"error": "Folder unavailable"}

            folder_path = folder["path"]
            if not os.path.exists(folder_path):
                self.folder_registry.update_status(folder_id, "error", f"Path not found: {folder_path}")
                return {"error": "Path not found"}

            self.folder_registry.update_status(folder_id, "indexing")
            logger.info(f"Starting index for folder {folder_id}: {folder_path}")

            # 1. Scan disk for current files
            disk_files = self._scan_folder(folder_path)
            if self._cancel:
                return {"cancelled": True}

            # 2. Get manifest for this folder
            entries = {row["file_path"]: row for row in self.manifest.get_all(folder_id)}
            manifest_paths = set(entries)
            disk_paths = set(disk_files.keys())

            # 3. Classify changes
            new_files = disk_paths - manifest_paths
            deleted_files = manifest_paths - disk_paths
            existing_files = disk_paths & manifest_paths

            # Check modified files (mtime changed)
            modified_files = []
            for path in existing_files:
                manifest_entry = entries[path]
                is_code = os.path.splitext(path.lower())[1] not in DOCUMENT_EXTENSIONS
                if (len(manifest_entry["doc_id"]) == 32
                        or (manifest_entry["mtime"], manifest_entry["size"]) != disk_files[path]
                        or (is_code and manifest_entry.get("index_version", 1) < CODE_INDEX_VERSION)):
                    modified_files.append(path)

            stats = {
                "new": len(new_files),
                "modified": len(modified_files),
                "deleted": len(deleted_files),
                "unchanged": len(existing_files) - len(modified_files),
                "errors": 0,
            }

            logger.info(f"Folder {folder_id} diff: new={stats['new']}, modified={stats['modified']}, deleted={stats['deleted']}")

            # 4. Process deletions
            if deleted_files:
                for path in deleted_files:
                    self.vector_search.delete_by_source(path)
                    self.manifest.delete(path)
                logger.info(f"Deleted {len(deleted_files)} files from index")

            # 5. Process new + modified files
            files_to_process = list(new_files) + modified_files
            if files_to_process:
                processed = self._process_files(files_to_process, folder_id, progress_callback)
                stats["processed"] = processed
                stats["errors"] = len(files_to_process) - processed

            # 6. Update folder status
            total_files = len(disk_paths)
            self.folder_registry.update_status(folder_id, "idle", file_count=total_files)
            folder_stats = self.manifest.get_stats(folder_id)
            stats["indexed_files"] = folder_stats["count"]
            stats["indexed_chunks"] = folder_stats["total_chunks"] or 0

            logger.info(f"Index complete for folder {folder_id}: {stats}")
            return stats

        except Exception as e:
            logger.exception(f"Indexing failed for folder {folder_id}")
            self.folder_registry.update_status(folder_id, "error", str(e))
            return {"error": str(e)}
        finally:
            self._writer.release()
            with self._lock:
                self._indexing = False

    def _scan_folder(self, folder_path: str) -> Dict[str, tuple]:
        """Scan folder and return {file_path: (mtime, size)} for supported files."""
        files = {}
        def scan_error(error):
            raise error

        for root, dirs, filenames in os.walk(folder_path, onerror=scan_error, followlinks=False):
            # Filter directories
            dirs[:] = [d for d in dirs if not self._should_skip_folder(os.path.join(root, d))]

            for f in filenames:
                full_path = os.path.join(root, f)
                if os.path.islink(full_path) or not self.file_indexer.is_supported_file(full_path):
                    continue
                try:
                    stat = os.stat(full_path)
                    files[full_path] = (stat.st_mtime, stat.st_size)
                except FileNotFoundError:
                    continue
        return files

    def _should_skip_folder(self, folder_path: str) -> bool:
        return self.file_indexer._should_skip_folder(folder_path)

    def _process_files(
        self,
        file_paths: List[str],
        folder_id: int,
        progress_callback: Optional[Callable[[int, int, str], None]] = None,
    ) -> int:
        """Process files through FileIndexer and add to vector search."""
        if not file_paths:
            return 0

        processed = 0
        batch = []
        count = 0
        if progress_callback:
            progress_callback(0, len(file_paths), "")
        for doc in self.file_indexer.process_files(file_paths):
            if self._cancel:
                return processed
            path = doc["metadata"]["source"]
            doc["id"] = hashlib.sha256(f"{path}\0{doc['content']}".encode()).hexdigest()
            chunks = self.vector_search._recursive_text_split(doc["content"])
            if doc["metadata"]["type"] not in DOCUMENT_EXTENSIONS:
                comments = self.file_indexer.code_comment_summary(doc["content"])
                symbols = self.file_indexer.code_symbol_summary(doc["content"])
                comment_chunks = self.vector_search._recursive_text_split(comments)
                symbol_chunks = self.vector_search._recursive_text_split(symbols)
                doc["comment_chunks"] = len(comment_chunks)
                doc["symbol_chunks"] = len(symbol_chunks)
                chunks = comment_chunks + symbol_chunks + chunks
            if batch and count + len(chunks) > self.batch_size:
                processed += self._publish(batch, folder_id)
                if progress_callback:
                    progress_callback(processed, len(file_paths), batch[-1][0]["metadata"]["filename"])
                batch, count = [], 0
            batch.append((doc, chunks))
            count += len(chunks)
        if batch and not self._cancel:
            processed += self._publish(batch, folder_id)
            if progress_callback:
                progress_callback(processed, len(file_paths), batch[-1][0]["metadata"]["filename"])
        return processed

    def _publish(self, batch, folder_id):
        """Stage vectors first. SQLite publishes each revision and its text together."""
        ids, documents, metadata = [], [], []
        collection = self.vector_search.collection
        for doc, chunks in batch:
            for index, chunk in enumerate(chunks):
                ids.append(f"{doc['id']}_chunk_{index}")
                documents.append(chunk)
                chunk_meta = dict(doc["metadata"], folder_id=folder_id, chunk_index=index)
                if index < doc.get("comment_chunks", 0):
                    chunk_meta["chunk_kind"] = "comment"
                elif index < doc.get("comment_chunks", 0) + doc.get("symbol_chunks", 0):
                    chunk_meta["chunk_kind"] = "symbol"
                metadata.append(chunk_meta)
                if len(ids) == self.batch_size:
                    if self._cancel:
                        return 0
                    self.vector_search._process_batch(ids, documents, metadata)
                    ids, documents, metadata = [], [], []
        if ids:
            self.vector_search._process_batch(ids, documents, metadata)

        published = 0
        for doc, chunks in batch:
            meta = doc["metadata"]
            path = meta["source"]
            try:
                stat = os.stat(path)
            except FileNotFoundError:
                continue
            if (stat.st_mtime_ns, stat.st_size) != (meta["mtime_ns"], meta["size"]):
                continue
            self.manifest.upsert(path, folder_id, doc["id"], stat.st_mtime, stat.st_size,
                                 len(chunks), time.time(), chunks,
                                 index_version=CODE_INDEX_VERSION)
            published += 1
            previous = collection.get(where={"source": path}, include=[])["ids"]
            current_ids = {f"{doc['id']}_chunk_{index}" for index in range(len(chunks))}
            stale = [cid for cid in previous if cid not in current_ids]
            if stale:
                collection.delete(ids=stale)
        return published

    def index_all_enabled(self, progress_callback: Optional[Callable[[int, int, str], None]] = None) -> Dict:
        """Index all enabled folders sequentially."""
        folders = self.folder_registry.get_enabled()
        total_stats = {"new": 0, "modified": 0, "deleted": 0, "processed": 0, "errors": 0}

        for folder in folders:
            result = self.index_folder(folder["id"], progress_callback)
            if self._cancel:
                break
            for k in total_stats:
                if k in result:
                    total_stats[k] += result[k]

        return total_stats

    def cleanup_all(self) -> int:
        """Remove index entries for files that no longer exist on disk."""
        with self._writer:
            return self._cleanup_missing()

    def _cleanup_missing(self):
        total_removed = 0
        for folder in self.folder_registry.get_enabled():
            folder_path = folder["path"]
            if not os.path.exists(folder_path):
                continue

            manifest_paths = self.manifest.get_paths(folder["id"])
            missing = [p for p in manifest_paths if not os.path.exists(p)]

            for path in missing:
                self.vector_search.delete_by_source(path)
                self.manifest.delete(path)
                total_removed += 1

            if missing:
                logger.info(f"Cleaned up {len(missing)} deleted files from folder {folder['id']}")

        return total_removed

    def process_folder_events(self, folder_id, events):
        paths = {event[key] for event in events for key in ("src_path", "path") if event.get(key)}
        if paths:
            self.manifest.enqueue(folder_id, paths)
        with self._writer:
            folder = self.folder_registry.get_folder(folder_id)
            if not folder or not folder["enabled"] or not os.path.isdir(folder["path"]):
                return
            self._cancel = False
            pending = self.manifest.pending(folder_id)
            for path, token in pending.items():
                if self._cancel:
                    break
                if os.path.commonpath([folder["path"], path]) != folder["path"]:
                    self.manifest.acknowledge(token)
                    continue
                if not os.path.exists(path) or os.path.realpath(path) != path:
                    self.vector_search.delete_by_source(path)
                    self.manifest.delete(path)
                elif self.file_indexer.is_supported_file(path):
                    if not self._process_files([path], folder_id):
                        continue
                elif self.manifest.get(path):
                    self.vector_search.delete_by_source(path)
                    self.manifest.delete(path)
                self.manifest.acknowledge(token)
            count = len(self.manifest.get_paths(folder_id))
            self.folder_registry.update_status(folder_id, "idle", file_count=count)

    def remove_folder(self, folder_id):
        self.folder_registry.set_enabled(folder_id, False)
        with self._writer:
            collection = self.vector_search.collection
            collection.delete(where={"folder_id": folder_id})
            self.manifest.delete_by_folder(folder_id)
            self.folder_registry.remove_folder(folder_id)

    def cancel(self):
        self._cancel = True

    def is_indexing(self) -> bool:
        with self._lock:
            return self._indexing
