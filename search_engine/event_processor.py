"""Coalesce watcher updates on disk and replay unfinished paths after restart."""

import logging
import threading

logger = logging.getLogger(__name__)


class EventProcessor:
    def __init__(self, incremental_indexer, debounce_seconds=5.0):
        self.indexer = incremental_indexer
        self.debounce = debounce_seconds
        self._timers = {}
        self._lock = threading.RLock()
        self._running = True
        self._stopped = threading.Event()

    def resume(self):
        with self._lock:
            for folder in self.indexer.folder_registry.get_enabled():
                if self.indexer.manifest.pending(folder["id"]):
                    self._schedule_flush(folder["id"], self.debounce)

        threading.Thread(target=self._reconcile, daemon=True).start()

    def _reconcile(self):
        while not self._stopped.wait(900):
            try:
                self.indexer.index_all_enabled()
            except Exception:
                logger.exception("Folder reconciliation failed")

    def add_event(self, folder_id, event):
        paths = {event[key] for key in ("src_path", "path") if event.get(key)}
        with self._lock:
            if self._running and paths:
                self.indexer.manifest.enqueue(folder_id, paths)
                self._schedule_flush(folder_id, self.debounce)

    def _schedule_flush(self, folder_id, delay):
        previous = self._timers.get(folder_id)
        if previous:
            previous.cancel()
        timer = threading.Timer(delay, self._flush, args=(folder_id,))
        timer.daemon = True
        self._timers[folder_id] = timer
        timer.start()

    def _flush(self, folder_id):
        with self._lock:
            if self._timers.get(folder_id) is not threading.current_thread():
                return
            del self._timers[folder_id]
        self._drain(folder_id)
        with self._lock:
            if self._running and folder_id not in self._timers and self.indexer.manifest.pending(folder_id):
                self._schedule_flush(folder_id, max(30, self.debounce))

    def _drain(self, folder_id):
        try:
            self.indexer.process_folder_events(folder_id, [])
        except Exception:
            logger.exception("Could not process pending changes for folder %s", folder_id)

    def flush_all(self):
        with self._lock:
            folders = list(self._timers)
            for folder_id in folders:
                self._timers.pop(folder_id).cancel()
        for folder_id in folders:
            self._drain(folder_id)

    def stop(self):
        with self._lock:
            self._running = False
            self._stopped.set()
            for timer in self._timers.values():
                timer.cancel()
            self._timers.clear()
