"""Verify the installable ODF search path on the frozen 100-paper query set.

Run from the repository root with:
HF_HUB_OFFLINE=1 venv/bin/python evaluations/research100/verify_opening_text_app.py
"""

import json
import os
import statistics
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "ui_preview"))
os.environ.setdefault("HF_HUB_OFFLINE", "1")
os.environ.setdefault("ANONYMIZED_TELEMETRY", "False")

from search_engine import FileManifest, FolderRegistry, VectorSearch


def summarize(rows, split):
    positives = [r for r in rows if r["split"] == split and r["kind"] == "paraphrase"]
    negatives = [r for r in rows if r["split"] == split and r["kind"] == "negative"]
    return {
        "rank1": sum(r["actual"][:1] == [r["target"]] for r in positives),
        "top10": sum(r["target"] in r["actual"] for r in positives),
        "positive_total": len(positives),
        "negative_returns": sum(bool(r["actual"]) for r in negatives),
        "negative_total": len(negatives),
        "median_ms": round(statistics.median(r["elapsed_ms"] for r in rows if r["split"] == split), 1),
    }


def main():
    frozen = json.loads((ROOT / "advanced_comparison.json").read_text())["queries"]
    engine = VectorSearch(str(ROOT / "vectors_parallel"))
    engine.manifest = FileManifest(ROOT / "files_parallel.db")
    engine.folder_registry = FolderRegistry(ROOT / "folders_parallel.db")
    results = []
    for number, row in enumerate(frozen, 1):
        start = time.perf_counter()
        hits = engine.search(row["query"], top_k=10, group_by_file=True)
        elapsed = (time.perf_counter() - start) * 1000
        actual = [Path(hit["file_path"]).stem for hit in hits]
        current = row["current"]
        if set(actual) != set(current):
            raise AssertionError(f"Accepted files changed for {row['id']}: {actual} != {current}")
        results.append({**{key: row.get(key) for key in
                           ("id", "query", "split", "kind", "target")},
                        "actual": actual, "previous": current, "elapsed_ms": round(elapsed, 1)})
        if number % 25 == 0:
            print(f"Verified {number}/{len(frozen)}", flush=True)
    summary = {split: summarize(results, split) for split in ("development", "test")}
    output = {"method": "Actual ODF search with FTS5 opening-text rerank", "summary": summary,
              "queries": results}
    (ROOT / "opening_text_app_results.json").write_text(json.dumps(output, indent=2))
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
