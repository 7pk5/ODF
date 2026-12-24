"""Run ODF's actual indexing and search on the synthetic code corpus.

Usage: HF_HUB_OFFLINE=1 venv/bin/python evaluations/code100/evaluate.py
The generated corpus and vector index stay under evaluations/code100/state.
"""

import csv
import json
import os
import statistics
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT.parent / "research100" / "ui_preview"))
os.environ.setdefault("HF_HUB_OFFLINE", "1")
os.environ.setdefault("ANONYMIZED_TELEMETRY", "False")

from search_engine import FileIndexer, FileManifest, FolderRegistry, IncrementalIndexer, VectorSearch

CASES = json.loads((ROOT / "cases.json").read_text())
CORPUS = Path(os.environ.get("ODF_CODE_CORPUS", str(ROOT / "corpus")))
STATE = Path(os.environ.get("ODF_CODE_STATE", str(ROOT / "state")))
PREFIX = os.environ.get("ODF_CODE_PREFIX", "")
NEGATIVES = [
    "qzxv blorpt krindal", "nqjhvhh", "zzxxyy nonesuch token", "plinxor wamble nexth",
    "quorble snix variate", "glarbifizant cluster", "xqzq wumbulance", "frabnix jollo rec",
    "purple marmalade jellyfish orbit", "aqua elephant cardamom trumpet",
    "find the cathedral organ pipe tuning schedule", "search for lunar cheese recipes",
    "where is the glacier expedition passport list", "locate the circus acrobat costume budget",
    "which file computes asteroid mining royalties", "show the medieval castle moat census",
    "find the dinosaur fossil paint inventory", "who handles spaceship karaoke tickets",
    "where are the bakery croissant oven logs", "find the underwater orchestra seating chart",
]


def score(rows, kind, zone=None):
    subset = [r for r in rows if r["kind"] == kind and (zone is None or r.get("zone") == zone)]
    if kind == "negative":
        return {"total": len(subset), "returned": sum(bool(r["results"]) for r in subset)}
    ranks = [r["results"].index(r["target"]) + 1 if r["target"] in r["results"] else None
             for r in subset]
    return {"total": len(subset), "top1": sum(rank == 1 for rank in ranks),
            "top3": sum(rank is not None and rank <= 3 for rank in ranks),
            "top10": sum(rank is not None for rank in ranks)}


def main():
    STATE.mkdir(exist_ok=True)
    engine = VectorSearch(str(STATE / "vectors"))
    manifest = FileManifest(STATE / "files.db")
    registry = FolderRegistry(STATE / "folders.db")
    root = str(CORPUS.resolve())
    folder = next((f["id"] for f in registry.get_all() if f["path"] == root), None)
    if folder is None:
        folder = registry.add_folder(root)
    indexer = IncrementalIndexer(engine, FileIndexer(), manifest, registry)
    start = time.perf_counter()
    progress = []
    def on_progress(done, total, filename):
        if done == total or done % 10 == 0:
            print(f"Indexed {done}/{total}: {filename}", flush=True)
        progress.append((done, total))
    indexing = indexer.index_folder(folder, on_progress)
    indexing_ms = round((time.perf_counter() - start) * 1000, 1)
    if indexing.get("error") or manifest.get_stats(folder)["count"] != len(CASES):
        raise RuntimeError(f"Incomplete code index: {indexing}")
    assert engine.collection.count() == indexing["indexed_chunks"]

    extraction = []
    for case in CASES:
        path = CORPUS / case["file"]
        content = indexer.file_indexer._extract_content(str(path), path.suffix.lower())
        extraction.append({"file": case["file"], "zone": case["zone"],
                           "target_present": case["function"] in content,
                           "extracted_chars": len(content)})

    queries = [{"kind": "semantic", "query": c["query"], "target": c["file"],
                "zone": c["zone"], "language": c["language"]} for c in CASES]
    queries += [{"kind": "identifier", "query": c["identifier_query"], "target": c["file"],
                 "zone": c["zone"], "language": c["language"]} for c in CASES if c["zone"] == "after_100k"]
    queries += [{"kind": "negative", "query": q, "target": None} for q in NEGATIVES]
    results = []
    for number, row in enumerate(queries, 1):
        start = time.perf_counter()
        hits = engine.search(row["query"], top_k=10, group_by_file=True)
        elapsed = (time.perf_counter() - start) * 1000
        results.append({**row, "results": [Path(h["file_path"]).name for h in hits],
                        "elapsed_ms": round(elapsed, 1)})
        if number % 25 == 0:
            print(f"Searched {number}/{len(queries)}", flush=True)

    summary = {"files": len(CASES), "languages": len({c["language"] for c in CASES}),
               "total_source_mb": round(sum((CORPUS / c["file"]).stat().st_size for c in CASES) / 1e6, 2),
               "indexed_chunks": engine.collection.count(), "indexing_s": round(indexing_ms / 1000, 1),
               "all_targets_extracted": sum(x["target_present"] for x in extraction),
               "tail_targets_extracted": sum(x["target_present"] for x in extraction if x["zone"] == "after_100k"),
               "semantic": score(results, "semantic"),
               "semantic_by_zone": {zone: score(results, "semantic", zone)
                                    for zone in ("opening", "middle", "after_100k")},
               "identifier": score(results, "identifier"),
               "negative": score(results, "negative"),
               "median_query_ms": round(statistics.median(r["elapsed_ms"] for r in results), 1),
               "p95_query_ms": round(sorted(r["elapsed_ms"] for r in results)[round((len(results) - 1) * .95)], 1)}
    (ROOT / f"{PREFIX}results.json").write_text(json.dumps({"summary": summary, "indexing": indexing,
                                                             "extraction": extraction, "queries": results}, indent=2))
    with (ROOT / f"{PREFIX}results.csv").open("w", newline="") as out:
        writer = csv.DictWriter(out, fieldnames=["kind", "language", "zone", "query", "target", "rank", "returned", "elapsed_ms", "top3"])
        writer.writeheader()
        for row in results:
            writer.writerow({"kind": row["kind"], "language": row.get("language", ""),
                             "zone": row.get("zone", ""), "query": row["query"],
                             "target": row["target"] or "",
                             "rank": row["results"].index(row["target"]) + 1 if row["target"] in row["results"] else "",
                             "returned": len(row["results"]), "elapsed_ms": row["elapsed_ms"],
                             "top3": "; ".join(row["results"][:3])})
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
