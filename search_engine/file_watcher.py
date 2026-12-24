"""
File Watcher - Watchdog-based filesystem monitoring for indexed folders.
"""

import os
import threading
from pathlib import Path
from typing import Dict, Optional, Callable
from watchdog.observers import Observer
from watchdog.events import FileSystemEventHandler, FileSystemEvent
import logging

from .event_processor import EventProcessor
from .file_indexer import FileIndexer

logger = logging.getLogger(__name__)


class FolderEventHandler(FileSystemEventHandler):
    def __init__(self, folder_id: int, processor: EventProcessor, ignore_patterns: list):
        self.folder_id = folder_id
        self.processor = processor
        self.ignore_patterns = ignore_patterns
        self.file_indexer = FileIndexer()

    def _should_process(self, path: str) -> bool:
        # Skip directories
        if os.path.isdir(path):
            return False
        if not self.file_indexer.is_supported_file(path, allow_missing=True):
            indexer = getattr(self.processor, 'indexer', None)
            manifest = getattr(indexer, 'manifest', None)
            if manifest is None or manifest.get(path) is None:
                return False
        # Check ignore patterns
        name = os.path.basename(path)
        for pattern in self.ignore_patterns:
            if pattern.startswith('*') and name.endswith(pattern[1:]):
                return False
            if pattern == name:
                return False
        return True

    def on_created(self, event: FileSystemEvent):
        if not event.is_directory and self._should_process(event.src_path):
            self.processor.add_event(self.folder_id, {
                "type": "created",
                "path": event.src_path,
            })

    def on_modified(self, event: FileSystemEvent):
        if not event.is_directory and self._should_process(event.src_path):
            self.processor.add_event(self.folder_id, {
                "type": "modified",
                "path": event.src_path,
            })

    def on_deleted(self, event: FileSystemEvent):
        if not event.is_directory and self._should_process(event.src_path):
            self.processor.add_event(self.folder_id, {
                "type": "deleted",
                "path": event.src_path,
            })

    def on_moved(self, event: FileSystemEvent):
        if not event.is_directory:
            src_should = self._should_process(event.src_path)
            dst_should = self._should_process(event.dest_path)
            if src_should or dst_should:
                self.processor.add_event(self.folder_id, {
                    "type": "moved",
                    "src_path": event.src_path,
                    "path": event.dest_path,
                })


class WatcherManager:
    def __init__(
        self,
        processor: EventProcessor,
        ignore_patterns: Optional[list] = None,
    ):
        self.processor = processor
        self.ignore_patterns = ignore_patterns or [
            "*.tmp", "*.swp", "*.part", "~*", ".git", "node_modules", "__pycache__"
        ]
        self.observers: Dict[int, Observer] = {}
        self.handlers: Dict[int, FolderEventHandler] = {}
        self._lock = threading.RLock()

    def start_watcher(self, folder_id: int, folder_path: str):
        with self._lock:
            if folder_id in self.observers:
                self.stop_watcher(folder_id)

            if not os.path.exists(folder_path):
                logger.warning(f"Watch path does not exist: {folder_path}")
                return

            handler = FolderEventHandler(folder_id, self.processor, self.ignore_patterns)
            observer = Observer()
            observer.schedule(handler, folder_path, recursive=True)

            try:
                observer.start()
            except OSError as e:
                if e.errno == 28:  # ENOSPC - inotify watch limit reached
                    logger.warning(f"Inotify watch limit reached. Real-time watching disabled for {folder_path}. "
                                   "Increase limit with: echo fs.inotify.max_user_watches=524288 | sudo tee -a /etc/sysctl.conf && sudo sysctl -p")
                    return
                logger.warning(f"Failed to start watcher for {folder_path}: {e}")
                return

            self.observers[folder_id] = observer
            self.handlers[folder_id] = handler
            logger.info(f"Started watcher for folder {folder_id}: {folder_path}")

    def stop_watcher(self, folder_id: int):
        with self._lock:
            if folder_id in self.observers:
                self.observers[folder_id].stop()
                self.observers[folder_id].join(timeout=2.0)
                del self.observers[folder_id]
            if folder_id in self.handlers:
                del self.handlers[folder_id]
            logger.info(f"Stopped watcher for folder {folder_id}")

    def stop_all(self):
        with self._lock:
            for fid in list(self.observers.keys()):
                self.stop_watcher(fid)

    def is_watching(self, folder_id: int) -> bool:
        with self._lock:
            return folder_id in self.observers

    def update_ignore_patterns(self, patterns: list):
        with self._lock:
            self.ignore_patterns = patterns
            for handler in self.handlers.values():
                handler.ignore_patterns = patterns
