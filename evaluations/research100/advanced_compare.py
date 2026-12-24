"""Reproducible local comparison of retrieval and reranking on frozen ODF queries.

Usage: HF_HUB_OFFLINE=1 venv/bin/python evaluations/research100/advanced_compare.py
The ONNX reranker must already be cached in reranker_cache/ for offline runs.
"""

import hashlib
import json
import os
import re
import resource
import sqlite3
import statistics
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "ui_preview"))
os.environ.setdefault("HF_HUB_OFFLINE", "1")
os.environ.setdefault("ANONYMIZED_TELEMETRY", "False")

from fastembed.rerank.cross_encoder import TextCrossEncoder
from search_engine import FileManifest, FolderRegistry, VectorSearch

RERANKER = "Xenova/ms-marco-MiniLM-L-6-v2"
CACHE = str(ROOT / "reranker_cache")
POOL = 20
DENSE_CHUNKS = 80
STOP = set("a an and are as at be by can do does for from how in is it of on or the to what when where which who with using via one".split())


def ms(start):
    return (time.perf_counter() - start) * 1000


def ids_to_papers(items):
    return [item[0] if isinstance(item, tuple) else item for item in items]


def percentile(values, fraction):
    if not values:
        return 0.0
    values = sorted(values)
    return values[round((len(values) - 1) * fraction)]


def main():
    query_file = ROOT / "queries.json"
    query_hash = hashlib.sha256(query_file.read_bytes()).hexdigest()
    expected = json.loads((ROOT / "summary.json").read_text())["query_file_sha256"]
    assert query_hash == expected, "Queries have changed since the original split"
    queries = [q for q in json.loads(query_file.read_text())
               if q["kind"] in ("paraphrase", "negative")]
    papers = {entry["arxiv_id"]: entry for entry in json.loads((ROOT / "manifest.json").read_text())}
    assert len(papers) == 100 and len(queries) == 130

    db = sqlite3.connect(":memory:")
    db.execute("CREATE VIRTUAL TABLE paper_fts USING fts5(paper_id UNINDEXED, title, abstract)")
    db.executemany("INSERT INTO paper_fts VALUES (?,?,?)",
                   [(pid, p["title"], p["abstract"]) for pid, p in papers.items()])

    engine = VectorSearch(str(ROOT / "vectors_parallel"))
    engine.manifest = FileManifest(ROOT / "files_parallel.db")
    engine.folder_registry = FolderRegistry(ROOT / "folders_parallel.db")
    assert engine.collection.count() == 9956
    reranker = TextCrossEncoder(RERANKER, cache_dir=CACHE, threads=4, cuda=False)

    def lexical(query):
        tokens = [term for term in re.findall(r"[^\W_]+", query.casefold())
                  if term not in STOP and len(term) > 1]
        if not tokens:
            return []
        expr = " OR ".join(f'"{term}"' for term in dict.fromkeys(tokens[:20]))
        rows = db.execute("SELECT paper_id, bm25(paper_fts, 0, 5, 1) AS score "
                          "FROM paper_fts WHERE paper_fts MATCH ? ORDER BY score LIMIT ?",
                          (expr, POOL)).fetchall()
        return [pid for pid, _ in rows]

    def dense(query):
        embedding = engine.embedder.embed_text(query).tolist()
        result = engine.collection.query(query_embeddings=[embedding],
                                         n_results=DENSE_CHUNKS,
                                         include=["documents", "metadatas", "distances"])
        best = {}
        for body, meta, distance in zip(result["documents"][0], result["metadatas"][0],
                                        result["distances"][0]):
            pid = Path(meta["source"]).stem
            if pid in papers and pid not in best:
                best[pid] = {"passage": body, "cosine": 1 - distance}
        return list(best), best

    def fuse(dense_ids, lexical_ids):
        score = {}
        for ranked in (dense_ids[:POOL], lexical_ids[:POOL]):
            for rank, pid in enumerate(ranked, 1):
                score[pid] = score.get(pid, 0) + 1 / (60 + rank)
        return sorted(score, key=lambda pid: (-score[pid], pid))[:POOL]

    def run_one(query, with_current=True):
        start = time.perf_counter()
        dense_ids, passages = dense(query)
        dense_time = ms(start)
        start_bm = time.perf_counter()
        lexical_ids = lexical(query)
        bm_time = ms(start_bm)
        hybrid = fuse(dense_ids, lexical_ids)
        hybrid_time = dense_time + bm_time
        inputs = [papers[pid]["title"] + ". " + papers[pid]["abstract"] for pid in hybrid]
        start_re = time.perf_counter()
        scores = [float(score) for score in reranker.rerank(query, inputs, batch_size=8)] if inputs else []
        rerank_time = ms(start_re)
        ranked = sorted(zip(hybrid, scores), key=lambda item: -item[1])
        current_start = time.perf_counter()
        current = [Path(hit["file_path"]).stem for hit in
                   engine.search(query, top_k=10, group_by_file=True)] if with_current else []
        current_time = ms(current_start) if with_current else None
        return {
            "dense": dense_ids[:10], "bm25": lexical_ids[:10],
            "hybrid": hybrid[:10], "reranked": [pid for pid, _ in ranked[:10]],
            "rerank_top_score": ranked[0][1] if ranked else None,
            "current": current,
            "times_ms": {"dense": dense_time, "bm25": bm_time,
                         "hybrid": hybrid_time, "reranked": hybrid_time + rerank_time,
                         "current": current_time},
        }

    rows = []
    for number, query in enumerate(queries, 1):
        outcomes = run_one(query["query"])
        rows.append({**{key: query.get(key) for key in
                       ("id", "query", "split", "kind", "target", "field", "negative_family")},
                     **outcomes})
        if number % 10 == 0:
            print(f"Evaluated {number}/{len(queries)}", flush=True)

    # Query-level abstention, selected using only development labels.
    dev = [r for r in rows if r["split"] == "development"]
    score_values = sorted(set(r["rerank_top_score"] for r in dev
                              if r["rerank_top_score"] is not None))
    cutoffs = [float("-inf")] + [(a + b) / 2 for a, b in zip(score_values, score_values[1:])] + [float("inf")]
    def balance(cutoff):
        positives = [r for r in dev if r["kind"] == "paraphrase"]
        negatives = [r for r in dev if r["kind"] == "negative"]
        positive_accept = sum(r["rerank_top_score"] is not None and
                              r["rerank_top_score"] >= cutoff for r in positives) / len(positives)
        negative_reject = sum(r["rerank_top_score"] is None or
                              r["rerank_top_score"] < cutoff for r in negatives) / len(negatives)
        return (positive_accept + negative_reject) / 2
    cutoff = max(cutoffs, key=lambda value: (balance(value), value))
    for row in rows:
        row["reranked_gated"] = (row["reranked"] if row["rerank_top_score"] is not None
                                 and row["rerank_top_score"] >= cutoff else [])
        row["times_ms"]["reranked_gated"] = row["times_ms"]["reranked"]

    methods = ("current", "dense", "bm25", "hybrid", "reranked", "reranked_gated")
    summary = {}
    for split in ("development", "test"):
        group = [row for row in rows if row["split"] == split]
        positive = [row for row in group if row["kind"] == "paraphrase"]
        negative = [row for row in group if row["kind"] == "negative"]
        summary[split] = {}
        for method in methods:
            ranks = [(r[method].index(r["target"]) + 1) if r["target"] in r[method] else None
                     for r in positive]
            latency = [row["times_ms"][method] for row in group]
            summary[split][method] = {
                "hit_1": sum(rank == 1 for rank in ranks),
                "hit_3": sum(rank is not None and rank <= 3 for rank in ranks),
                "hit_10": sum(rank is not None for rank in ranks),
                "mrr_10": round(sum(1 / rank for rank in ranks if rank) / len(ranks), 4),
                "positive_count": len(positive),
                "negative_returns": sum(bool(r[method]) for r in negative),
                "negative_count": len(negative),
                "p50_ms": round(percentile(latency, .5), 1),
                "p95_ms": round(percentile(latency, .95), 1),
            }

    short_cases = []
    for query in ("ai", "brain", "checkpoint", "biology", "climate"):
        result = run_one(query)
        short_cases.append({"query": query,
                            "current": result["current"][:3],
                            "bm25": result["bm25"][:3],
                            "hybrid": result["hybrid"][:3],
                            "reranked": result["reranked"][:3]})

    data = {
        "protocol": {"corpus_papers": 100, "indexed_passages": 9956,
                     "query_sha256": query_hash, "query_count": len(queries),
                     "reranker": RERANKER, "reranker_cache": CACHE,
                     "candidate_pool": POOL, "dense_chunk_fetch": DENSE_CHUNKS,
                     "reranker_cutoff_dev_only": cutoff,
                     "development_balanced_accept_reject": balance(cutoff),
                     "peak_process_rss_mib": round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024, 1)},
        "summary": summary, "short_cases": short_cases, "queries": rows,
    }
    (ROOT / "advanced_comparison.json").write_text(json.dumps(data, indent=2))
    print(json.dumps({"protocol": data["protocol"], "summary": summary}, indent=2), flush=True)


if __name__ == "__main__":
    main()
