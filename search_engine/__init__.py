"""
ODF Search Engine Package
"""

from .embedder import Embedder
from .file_indexer import FileIndexer
from .vector_search import VectorSearch
from .file_manifest import FileManifest
from .folder_registry import FolderRegistry
from .incremental_indexer import IncrementalIndexer
from .file_watcher import WatcherManager, FolderEventHandler
from .event_processor import EventProcessor

__all__ = [
    "Embedder",
    "FileIndexer",
    "VectorSearch",
    "FileManifest",
    "FolderRegistry",
    "IncrementalIndexer",
    "WatcherManager",
    "FolderEventHandler",
    "EventProcessor",
]
