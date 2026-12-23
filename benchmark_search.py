"""Run with HF_HUB_OFFLINE=1 venv/bin/python benchmark_search.py using cached BGE."""
import json
import math
import os
import platform
import statistics
import tempfile
import time
from importlib.metadata import version
from pathlib import Path

from search_engine import FileIndexer, FileManifest, FolderRegistry, IncrementalIndexer, VectorSearch

# Each row has one labeled relevant document.
CASES = [
    ("travel", "Reimbursement for train tickets and hotel bills.", "business trip expenses"),
    ("leave", "Employees receive annual paid vacation days.", "time off work"),
    ("finance", "Invoice number ZX-39181 for replacement parts.", "ZX-39181"),
    ("garden", "Water tomato plants regularly in dry weather.", "growing vegetables"),
    ("database", "The backup runs nightly. Restore from a snapshot.", "recover lost data"),
    ("transport", "The bus departs from the central station.", "bus timetable"),
    ("energy", "Rooftop photovoltaic panels generate electricity.", "solar power"),
    ("school", "विद्यार्थियों के लिए छात्रवृत्ति आवेदन", "छात्रवृत्ति"),
    ("rain", "पावसाळ्यात पावसाचे पाणी साठवणे", "पावसाचे"),
    ("code", "Call parse_invoice_items before exporting.", "parse_invoice_items"),
    ("meeting", "Board members approved the quarterly budget.", "meeting.txt"),
    ("handbook", "Employee policies and procedures for the office. " * 600, "office policies"),
]


def run():
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        docs = root / "docs"
        docs.mkdir()
        for name, content, _ in CASES:
            (docs / f"{name}.txt").write_text(content, encoding="utf8")
        engine = VectorSearch(str(root / "vectors"))
        registry = FolderRegistry(root / "folders.db")
        folder = registry.add_folder(str(docs))
        indexer = IncrementalIndexer(engine, FileIndexer(), FileManifest(root / "files.db"), registry)
        start = time.perf_counter()
        stats = indexer.index_folder(folder)
        elapsed = time.perf_counter() - start
        assert stats["processed"] == len(CASES), stats
        timings, gains, counts = [], [], []
        for _ in range(3):
            for name, _, query in CASES:
                start = time.perf_counter()
                hits = engine.search(query, top_k=10, group_by_file=True)
                timings.append(1000 * (time.perf_counter() - start))
                names = [hit["filename"] for hit in hits]
                counts.append(len(names))
                target = f"{name}.txt"
                gains.append(1 / math.log2(names.index(target) + 2) if target in names else 0)
        report = dict(platform=platform.platform(), cpus=os.cpu_count(), model=engine.embedder.model_name,
                      versions={p: version(p) for p in ("chromadb", "fastembed", "onnxruntime")},
                      files=len(CASES), files_per_second=len(CASES) / elapsed,
                      recall10=statistics.mean(bool(g) for g in gains), ndcg10=statistics.mean(gains),
                      mean_files=statistics.mean(counts), p95_ms=sorted(timings)[math.ceil(.95 * len(timings)) - 1])
        if platform.system() == "Linux":
            import resource
            report["peak_rss_mib"] = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024
        print(json.dumps(report, indent=2))


if __name__ == "__main__":
    run()
