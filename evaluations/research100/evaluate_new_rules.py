"""Evaluate the current local ODF search rules on the frozen 100-paper index."""

import hashlib
import json
import os
from pathlib import Path
import sys
import time

ROOT = Path(__file__).resolve().parent
PREVIEW = ROOT / "ui_preview"
os.environ["HF_HUB_OFFLINE"] = "1"
os.environ["ANONYMIZED_TELEMETRY"] = "False"
sys.path.insert(0, str(PREVIEW))

from search_engine import FileManifest, FolderRegistry, VectorSearch


def run():
    query_bytes = (ROOT / "queries.json").read_bytes()
    expected = json.loads((ROOT / "summary.json").read_text())["query_file_sha256"]
    assert hashlib.sha256(query_bytes).hexdigest() == expected
    queries = json.loads(query_bytes)
    engine = VectorSearch(str(ROOT / "vectors_parallel"))
    engine.manifest = FileManifest(ROOT / "files_parallel.db")
    engine.folder_registry = FolderRegistry(ROOT / "folders_parallel.db")
    assert engine.collection.count() == 9956
    rows = []
    for query in queries:
        start = time.perf_counter()
        hits = engine.search(query["query"], top_k=10, group_by_file=True)
        ids = [Path(hit["file_path"]).stem for hit in hits]
        target = query["target"]
        rows.append({
            "query_id": query["id"], "query": query["query"], "kind": query["kind"],
            "split": query["split"], "negative_family": query.get("negative_family"),
            "rank": ids.index(target) + 1 if target in ids else None,
            "latency_ms": round((time.perf_counter() - start) * 1000, 2),
            "hits": [{"paper": pid, "raw_cosine": round(hit["base_score"], 4),
                      "reason": hit["match_reason"]} for pid, hit in zip(ids, hits)],
        })
    path = ROOT / "new_rules_results.json"
    path.write_text(json.dumps(rows, indent=2))
    for split in ("development", "test"):
        for kind in ("paraphrase", "title", "negative"):
            group = [row for row in rows if row["split"] == split and row["kind"] == kind]
            print(split, kind, len(group),
                  "top1", sum(row["rank"] == 1 for row in group),
                  "top10", sum(row["rank"] is not None for row in group),
                  "returning_files", sum(bool(row["hits"]) for row in group), flush=True)
    print(path)


if __name__ == "__main__":
    run()
