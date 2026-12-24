"""Add production-equivalent comment chunks to cached code vectors, then search.

This reuses the baseline body embeddings; a fresh index would embed those same
unchanged body chunks again. Summary chunks use ODF's current BGE embedder.
"""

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

from search_engine import FileIndexer, FileManifest, FolderRegistry, VectorSearch
from evaluate import CASES, NEGATIVES, score

CORPUS = Path(os.environ.get("ODF_CODE_CORPUS", str(ROOT / "corpus")))
STATE = Path(os.environ.get("ODF_CODE_STATE", str(ROOT / "state")))
PREFIX = os.environ.get("ODF_CODE_PREFIX", "")
MODE = os.environ.get("ODF_CODE_SUMMARY_MODE", "comments")
assert MODE in ("comments", "symbols")


def main():
    state = STATE
    engine = VectorSearch(str(state / "vectors"))
    manifest = FileManifest(state / "files.db")
    engine.manifest = manifest
    engine.folder_registry = FolderRegistry(state / "folders.db")
    indexer = FileIndexer()
    started = time.perf_counter()
    added = 0
    for number, case in enumerate(CASES, 1):
        path = str((CORPUS / case["file"]).resolve())
        record = manifest.get(path)
        if not record:
            raise RuntimeError(f"Missing baseline file: {path}")
        current = engine.collection.get(where={"source": path},
                                        include=["documents", "metadatas", "embeddings"])
        order = sorted(range(len(current["ids"])), key=lambda n: current["metadatas"][n]["chunk_index"])
        original = [current["documents"][n] for n in order]
        if len(original) != record["chunks_count"]:
            raise RuntimeError(f"Unexpected chunk count for {path}")
        content = indexer._extract_content(path, Path(path).suffix.lower())
        summary = (indexer.code_comment_summary(content) if MODE == "comments"
                   else indexer.code_symbol_summary(content))
        extras = engine._recursive_text_split(summary) if summary else []
        assert extras, path
        new_chunks = extras + original
        vectors = engine.embedder.embed_texts(extras).tolist() + [current["embeddings"][n].tolist() for n in order]
        template = current["metadatas"][order[0]]
        for start in range(0, len(new_chunks), 64):
            indexes = list(range(start, min(start + 64, len(new_chunks))))
            metadatas = []
            for i in indexes:
                meta = dict(template, chunk_index=i)
                if i < len(extras):
                    meta["chunk_kind"] = "comment" if MODE == "comments" else "symbol"
                else:
                    meta.pop("chunk_kind", None)
                metadatas.append(meta)
            engine.collection.upsert(
                ids=[f"{record['doc_id']}_chunk_{i}" for i in indexes],
                documents=[new_chunks[i] for i in indexes],
                embeddings=[vectors[i] for i in indexes],
                metadatas=metadatas)
        manifest.upsert(path, record["folder_id"], record["doc_id"], record["mtime"],
                        record["size"], len(new_chunks), record["indexed_at"], new_chunks,
                        index_version=2)
        added += len(extras)
        if number % 20 == 0:
            print(f"Added summaries to {number}/{len(CASES)} files", flush=True)

    duration = round(time.perf_counter() - started, 1)
    if engine.collection.count() != sum(row["chunks_count"] for row in manifest.get_all()):
        raise RuntimeError("Vector and manifest chunk counts differ")
    queries = [{"kind": "semantic", "query": c["query"], "target": c["file"],
                "zone": c["zone"], "language": c["language"]} for c in CASES]
    queries += [{"kind": "identifier", "query": c["identifier_query"], "target": c["file"],
                 "zone": c["zone"], "language": c["language"]} for c in CASES if c["zone"] == "after_100k"]
    queries += [{"kind": "negative", "query": q, "target": None} for q in NEGATIVES]
    results = []
    for number, row in enumerate(queries, 1):
        started_query = time.perf_counter()
        hits = engine.search(row["query"], top_k=10, group_by_file=True)
        results.append({**row, "results": [Path(hit["file_path"]).name for hit in hits],
                        "elapsed_ms": round((time.perf_counter() - started_query) * 1000, 1)})
        if number % 25 == 0:
            print(f"Searched {number}/{len(queries)}", flush=True)
    summary = {"files": len(CASES), "summary_chunks_added": added,
               "indexed_chunks": engine.collection.count(), "cached_vector_update_s": duration,
               "semantic": score(results, "semantic"),
               "semantic_by_zone": {zone: score(results, "semantic", zone)
                                    for zone in ("opening", "middle", "after_100k")},
               "identifier": score(results, "identifier"), "negative": score(results, "negative"),
               "median_query_ms": round(statistics.median(r["elapsed_ms"] for r in results), 1)}
    (ROOT / f"{PREFIX}enhanced_results.json").write_text(json.dumps({"summary": summary, "queries": results}, indent=2))
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
