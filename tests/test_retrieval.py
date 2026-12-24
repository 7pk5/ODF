import tempfile
import unittest
import uuid
import sqlite3
from contextlib import closing
from pathlib import Path
from unittest.mock import Mock, patch

import chromadb
import numpy as np

from search_engine import EventProcessor, FileIndexer, FileManifest, FolderRegistry, IncrementalIndexer, VectorSearch
from search_engine.file_watcher import FolderEventHandler
from ui.components import passage_snippet


class TestEmbedder:
    def embed_texts(self, texts):
        return np.array([[1., 0.] if "dominant" in text else [0., 1.] for text in texts])

    def embed_text(self, query):
        if query == "unrelated":
            return np.array([0.5, 0.8660254])
        if query.startswith("weak"):
            return np.array([0.7, 0.7141428])
        if query in {"oldvalue", "newvalue", "tracking", "ZX-39181", "XA-704"}:
            return np.array([0., 1.])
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
        observed = []
        def progress(current, total, filename):
            observed.append((current, total, self.manifest.get_stats(self.folder)["count"]))
        report = self.indexer.index_folder(self.folder, progress)
        self.assertEqual(report["indexed_files"], 9)
        self.assertGreater(report["indexed_chunks"], 9)
        self.assertEqual(observed[0][:2], (0, 9))
        self.assertEqual(observed[-1], (9, 9, 9))
        self.assertTrue(all(published >= current for current, _, published in observed))
        with patch.object(self.engine.embedder, "embed_text", wraps=self.engine.embedder.embed_text) as embed:
            hits = self.search("unrelated", {"type": ".txt"})
            embed.assert_called_once()
        self.assertEqual(len({hit["file_path"] for hit in hits}), 8)
        self.assertEqual(self.search("unrelated", {"filename": "long.txt"}), [])
        self.assertEqual(len(self.search("dominant", {"filename": "long.txt"})), 1)
        self.assertEqual(self.search("record", {"type": ".pdf"}), [])
        self.registry.set_enabled(self.folder, False)
        self.assertEqual(self.search("record"), [])

    def test_short_query_needs_more_evidence_and_word_boundaries(self):
        (self.docs / "reference.txt").write_text("record about wave dynamics")
        self.indexer.index_folder(self.folder)
        self.assertEqual(self.search("weak"), [])
        self.assertEqual(len(self.search("weak contextual search")), 1)
        weak = self.engine._candidate("one", {"filename": "paid.txt"}, "paid quickly", 0.2, "ai")
        exact = self.engine._candidate("two", {"filename": "ai.txt"}, "about AI systems", 0.2, "ai")
        self.assertFalse(weak["boosted"])
        self.assertEqual(self.engine._accepted([weak, exact], "ai"), [exact])
        self.assertEqual(exact["match_reason"], "Exact filename words")

    def test_explicit_filename_returns_only_that_file(self):
        target = self.docs / "Plan_2.0.zig"
        target.write_text("fn reconcile_delayed_inventory_updates() void {}\n")
        decoy = self.docs / "other.txt"
        decoy.write_text("Plan_2.0.zig is mentioned here as a reference")
        self.indexer.index_folder(self.folder)
        hits = self.search("plan_2.0.ZIG")
        self.assertEqual([hit["filename"] for hit in hits], [target.name])
        self.assertEqual(hits[0]["match_reason"], "Exact filename")
        self.assertEqual(self.search("absent_2.0.zig"), [])
        self.assertEqual(self.search("Plan_2.0.zig", {"type": ".txt"}), [])

    def test_semantic_results_need_comparable_evidence(self):
        strong = self.engine._candidate("a", {"filename": "a.pdf"}, "neural network", .785,
                                        "hardware memory limits")
        weak = self.engine._candidate("b", {"filename": "b.pdf"}, "unrelated text", .729,
                                      "hardware memory limits")
        close = self.engine._candidate("c", {"filename": "c.pdf"}, "related text", .752,
                                       "hardware memory limits")
        self.assertEqual(self.engine._accepted([strong, weak, close],
                                              "hardware memory limits"), [strong, close])

    def test_single_word_passage_mentions_need_semantic_support(self):
        strong = self.engine._candidate("a", {"filename": "a.pdf"}, "Climate response", .71,
                                        "climate")
        weak = self.engine._candidate("b", {"filename": "b.pdf"}, "Climate citation", .53,
                                      "climate")
        low = self.engine._candidate("c", {"filename": "climate.pdf"}, "Other subject", .2,
                                     "climate")
        self.assertEqual(self.engine._accepted([strong, weak, low], "climate"),
                         [strong, low])
        self.assertEqual(self.engine._accepted([weak], "climate"), [])
        identifier = self.engine._candidate("d", {"filename": "d.pdf"},
                                            "Order ZX-39181", .2, "ZX-39181")
        self.assertEqual(self.engine._accepted([identifier], "ZX-39181"), [identifier])
        snippet = passage_snippet("Unrelated preface " * 20 + "Climate response is measured here.",
                                  "climate")
        self.assertIn("Climate response", snippet)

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

    def test_opening_text_survives_upgrade_and_file_changes(self):
        path = str(self.docs / "paper.txt")
        self.manifest.upsert(path, self.folder, "first", 1, 20, 2, 1,
                             ["mixture experts memory", "different devices"])
        self.assertEqual(self.manifest.overview_ranks("memory devices"), [path])
        with closing(sqlite3.connect(self.manifest.db_path)) as conn, conn:
            conn.execute("DROP TABLE overview")
        upgraded = FileManifest(self.manifest.db_path)
        self.assertEqual(upgraded.overview_ranks("memory devices"), [path])
        upgraded.upsert(path, self.folder, "second", 2, 20, 1, 2, ["quantum optics"])
        self.assertEqual(upgraded.overview_ranks("memory devices"), [])
        self.assertEqual(upgraded.overview_ranks("quantum optics"), [path])
        upgraded.delete(path)
        self.assertEqual(upgraded.overview_ranks("quantum optics"), [])

    def test_opening_text_only_reorders_accepted_files(self):
        first = {"file_path": str(self.docs / "first.txt")}
        second = {"file_path": str(self.docs / "second.txt")}
        with patch.object(self.manifest, "overview_ranks",
                          return_value=[second["file_path"], str(self.docs / "rejected.txt")]):
            self.assertEqual(self.engine._rerank_accepted([first, second], "example"),
                             [second, first])

    def test_large_code_is_scanned_extracted_and_watched(self):
        source = self.docs / "case.py"
        source.write_text("def helper(value): return value + 1\n" * 3800 +
                          "def reconcile_delayed_updates(): return 'late marker'\n")
        plain = self.docs / "notes.txt"
        plain.write_text("A" * 120_000 + "late marker")
        uncommon = self.docs / "program.zig"
        uncommon.write_text("pub fn uncommon_language() void {}")
        extensionless = self.docs / "BUILD"
        extensionless.write_text("task compile_sources() { return true; }")
        utf16 = self.docs / "legacy.pas"
        utf16.write_text("procedure ReadLegacy; begin end;", encoding="utf-16")
        scripts = self.docs / "scripts"
        scripts.mkdir()
        nested = scripts / "run.unknown"
        nested.write_text("run build task")
        binary = self.docs / "image.data"
        binary.write_bytes(b"\x89PNG\r\n\x1a\n\x00\x00")
        indexer = FileIndexer()
        scanned = indexer.scan_directory(str(self.docs))
        self.assertIn(str(source), scanned)
        self.assertIn(str(uncommon), scanned)
        self.assertIn(str(extensionless), scanned)
        self.assertIn(str(utf16), scanned)
        self.assertIn(str(nested), scanned)
        self.assertNotIn(str(binary), scanned)
        self.assertIn("late marker", indexer._extract_content(str(source), ".py"))
        self.assertIn("uncommon_language", indexer._extract_content(str(uncommon), ".zig"))
        self.assertIn("ReadLegacy", indexer._extract_content(str(utf16), ".pas"))
        self.assertNotIn("late marker", indexer._extract_content(str(plain), ".txt"))
        watcher = FolderEventHandler(self.folder, Mock(indexer=Mock(manifest=self.manifest)), [])
        self.assertTrue(watcher._should_process(str(source)))
        self.assertTrue(watcher._should_process(str(uncommon)))
        self.assertFalse(watcher._should_process(str(binary)))

    def test_unfamiliar_source_extension_index_and_binary_replacement(self):
        source = self.docs / "program.zig"
        source.write_text("fn target() void { // dominant request routing\n }")
        self.assertEqual(self.indexer.index_folder(self.folder)["indexed_files"], 1)
        self.assertEqual(self.search("dominant request routing")[0]["filename"], source.name)
        source.write_bytes(b"\x89PNG\r\n\x1a\n\x00\x00")
        watcher = FolderEventHandler(self.folder, Mock(indexer=self.indexer), [])
        self.assertTrue(watcher._should_process(str(source)))
        self.indexer.process_folder_events(self.folder, [{"type": "modified", "path": str(source)}])
        self.assertEqual(self.indexer.index_folder(self.folder)["indexed_files"], 0)
        self.assertEqual(self.search("dominant request routing"), [])

    def test_code_comment_summary_is_indexed_before_body(self):
        source = self.docs / "module.rs"
        source.write_text("fn helper(value: i64) -> i64 { value + 1 }\n" * 20 +
                          "// Reconcile delayed inventory updates after a network outage.\n")
        self.assertEqual(self.indexer.index_folder(self.folder)["indexed_files"], 1)
        doc_id = self.manifest.get(str(source))["doc_id"]
        first = self.engine.collection.get(ids=[f"{doc_id}_chunk_0"], include=["documents"])
        self.assertIn("Reconcile delayed inventory updates", first["documents"][0])

    def test_uncommented_identifier_words_are_searchable(self):
        source = self.docs / "module.zig"
        source.write_text("fn helper_001(value: i64) -> i64 { return value; }\n" * 20 +
                          "fn reconcile_delayed_inventory_updates() void {}\n")
        self.assertEqual(self.indexer.index_folder(self.folder)["indexed_files"], 1)
        doc_id = self.manifest.get(str(source))["doc_id"]
        first = self.engine.collection.get(ids=[f"{doc_id}_chunk_0"],
                                           include=["documents", "metadatas"])
        self.assertIn("reconcile delayed inventory updates", first["documents"][0])
        self.assertEqual(first["metadatas"][0]["chunk_kind"], "symbol")
        self.assertNotIn("helper", first["documents"][0])
        candidate = self.engine._candidate("symbol", {"filename": source.name,
                                           "chunk_kind": "symbol"},
                                           first["documents"][0], .75,
                                           "delayed inventory updates")
        self.assertEqual(self.engine._accepted([candidate], "delayed inventory updates")[0]["match_reason"],
                         "Identifier terms")

    def test_existing_code_index_is_upgraded_once(self):
        source = self.docs / "module.zig"
        source.write_text("fn reconcile_delayed_inventory_updates() void {}\n")
        document = self.docs / "notes.txt"
        document.write_text("ordinary note")
        self.indexer.index_folder(self.folder)
        with closing(sqlite3.connect(self.manifest.db_path)) as conn, conn:
            conn.execute("UPDATE files SET index_version=1")
        report = self.indexer.index_folder(self.folder)
        self.assertEqual(report["modified"], 1)
        self.assertEqual(report["unchanged"], 1)
        self.assertEqual(self.manifest.get(str(source))["index_version"], 2)
        self.assertEqual(self.indexer.index_folder(self.folder)["modified"], 0)

    def test_reindex_removes_old_chunks_for_same_file_revision(self):
        source = self.docs / "module.zig"
        source.write_text("fn reconcile_delayed_inventory_updates() void {}\n")
        self.indexer.index_folder(self.folder)
        before = self.engine.collection.count()
        self.assertGreater(before, 1)
        with closing(sqlite3.connect(self.manifest.db_path)) as conn, conn:
            conn.execute("UPDATE files SET index_version=1")
        with patch.object(self.indexer.file_indexer, "code_symbol_summary", return_value=""):
            self.indexer.index_folder(self.folder)
        self.assertLess(self.engine.collection.count(), before)
        self.assertEqual(self.engine.collection.count(),
                         self.manifest.get(str(source))["chunks_count"])

    def test_legacy_manifest_schema_migrates(self):
        old_db = self.docs.parent / "old_manifest.db"
        with closing(sqlite3.connect(old_db)) as conn, conn:
            conn.execute("CREATE TABLE files (file_path TEXT PRIMARY KEY, folder_id INTEGER NOT NULL, "
                         "doc_id TEXT NOT NULL, mtime REAL NOT NULL, size INTEGER NOT NULL, "
                         "chunks_count INTEGER NOT NULL DEFAULT 0, indexed_at REAL NOT NULL)")
            conn.execute("INSERT INTO files VALUES (?,?,?,?,?,?,?)",
                         ("old.py", self.folder, "a" * 64, 1.0, 10, 1, 1.0))
        upgraded = FileManifest(old_db)
        self.assertEqual(upgraded.get("old.py")["index_version"], 1)
