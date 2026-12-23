import tempfile
import unittest
import uuid
from pathlib import Path
from unittest.mock import patch

import chromadb
import numpy as np

from search_engine import EventProcessor, FileIndexer, FileManifest, FolderRegistry, IncrementalIndexer, VectorSearch


class TestEmbedder:
    def embed_texts(self, texts):
        return np.array([[1., 0.] if "dominant" in text else [0., 1.] for text in texts])

    def embed_text(self, query):
        return np.array([1., 0.])


class RetrievalTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        root = Path(directory.name).resolve()
        self.docs = root / "docs"
        self.docs.mkdir()
        self.engine = VectorSearch.__new__(VectorSearch)
        client = chromadb.EphemeralClient()
        name = str(uuid.uuid4())
        self.engine.collection = client.create_collection(name, metadata={"hnsw:space": "cosine"})
        self.addCleanup(client.delete_collection, name)
        self.engine.embedder = TestEmbedder()
        self.registry = FolderRegistry(root / "folders.db")
        self.folder = self.registry.add_folder(str(self.docs))
        self.manifest = FileManifest(root / "manifest.db")
        self.indexer = IncrementalIndexer(self.engine, FileIndexer(), self.manifest, self.registry)

    def search(self, term, where=None):
        return self.engine.search(term, 8, where, group_by_file=True)

    def test_expand_and_filter(self):
        (self.docs / "long.txt").write_text("dominant " * 4000)
        for i in range(8):
            (self.docs / f"{i}.txt").write_text(f"record {i}")
        self.indexer.index_folder(self.folder)
        with patch.object(self.engine.embedder, "embed_text", wraps=self.engine.embedder.embed_text) as embed:
            hits = self.search("unrelated", {"type": ".txt"})
            embed.assert_called_once()
        self.assertEqual(len({hit["file_path"] for hit in hits}), 8)
        self.assertEqual(len(self.search("unrelated", {"filename": "long.txt"})), 1)
        self.assertEqual(self.search("record", {"type": ".pdf"}), [])
        self.registry.set_enabled(self.folder, False)
        self.assertEqual(self.search("record"), [])

    def test_partial_write_replay_move_and_delete(self):
        path = self.docs / "before.txt"
        path.write_text("oldvalue")
        self.indexer.index_folder(self.folder)
        self.indexer.batch_size = 1
        path.write_text("newvalue " * 400)
        events = EventProcessor(self.indexer, 300)
        events.add_event(self.folder, {"type": "modified", "path": str(path)})
        events.stop()
        original = self.engine._process_batch
        def interrupt(ids, documents, metadata):
            if metadata[0]["chunk_index"] == 0:
                return original(ids, documents, metadata)
            raise RuntimeError("failure")

        with patch.object(self.engine, "_process_batch", side_effect=interrupt):
            with self.assertRaises(RuntimeError):
                self.indexer.process_folder_events(self.folder, [])
        self.assertEqual(self.engine.collection.count(), 2)
        self.assertEqual(self.search("oldvalue")[0]["content"], "oldvalue")
        self.assertTrue(FileManifest(self.manifest.db_path).pending(self.folder))
        restarted = EventProcessor(self.indexer, 300)
        self.addCleanup(restarted.stop)
        restarted.resume()
        restarted.flush_all()
        self.assertFalse(self.manifest.pending(self.folder))
        self.assertFalse(self.manifest.lexical_hits("oldvalue", 8))
        self.assertTrue(self.search("newvalue")[0]["content"].startswith("newvalue"))
        dest = path.rename(self.docs / "after.txt")
        restarted.add_event(self.folder, {"type": "moved", "src_path": str(path), "path": str(dest)})
        restarted.add_event(self.folder, {"type": "modified", "path": str(dest)})
        restarted.flush_all()
        self.assertEqual(self.engine.get_all_source_paths(), {str(dest)})
        dest.unlink()
        self.assertFalse(self.search("newvalue"))
        self.indexer.index_folder(self.folder)
        self.assertEqual(self.engine.collection.count(), 0)
        self.assertFalse(self.manifest.lexical_hits("newvalue", 8))

    def test_failed_extraction_and_unchanged_scan(self):
        (self.docs / "empty.txt").touch()
        path = self.docs / "ok.txt"
        path.write_text("Order ZX-39181")
        self.indexer.index_folder(self.folder)
        self.assertEqual(self.manifest.get_paths(), {str(path)})
        self.assertEqual(self.indexer.index_folder(self.folder)["unchanged"], 1)
        self.assertEqual(self.search("ZX-39181")[0]["filename"], "ok.txt")
        self.indexer.remove_folder(self.folder)
        self.assertFalse(self.engine.collection.count())
        self.assertFalse(self.manifest.lexical_hits("ZX-39181", 8))
        self.assertIsNone(self.registry.get_folder(self.folder))

    def test_legacy_scan_and_lexical_only_match(self):
        path = self.docs / "reference.txt"
        path.write_text("tracking XA-704")
        stat = path.stat()
        old = "a" * 32
        self.engine.collection.add(ids=[old + "_chunk_0"], embeddings=[[0., 1.]],
                                   documents=["tracking XA-704"],
                                   metadatas=[{"source": str(path), "folder_id": self.folder,
                                               "filename": path.name}])
        self.manifest.upsert(str(path), self.folder, old, stat.st_mtime, stat.st_size, 1, 0)
        self.assertEqual(self.search("tracking")[0]["filename"], path.name)
        for i in range(30):
            (self.docs / f"decoy{i}.txt").write_text("dominant")
        self.assertEqual(self.indexer.index_folder(self.folder)["modified"], 1)
        self.assertEqual(self.engine.collection.count(), 31)
        if self.manifest.fts:
            self.assertIn(path.name, [hit["filename"] for hit in self.search("XA-704")])
        self.assertEqual(self.indexer.index_folder(self.folder)["unchanged"], 31)
