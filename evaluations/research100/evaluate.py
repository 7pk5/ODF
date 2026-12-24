"""Evaluate the frozen ODF release on the downloaded PDFs, without production data."""
import argparse
from collections import defaultdict
import csv
import hashlib
import json
import math
import os
from pathlib import Path
import platform
import re
import resource
import statistics
import sys
import time
import numpy as np
from importlib.metadata import version

ROOT = Path(__file__).resolve().parent
SOURCE = ROOT / "source"
WORKSPACE = ROOT.parents[1]
os.environ["HF_HUB_OFFLINE"] = "1"
os.environ["ANONYMIZED_TELEMETRY"] = "False"
if not (SOURCE / "models").exists():
    (SOURCE / "models").symlink_to(WORKSPACE / "models", target_is_directory=True)
sys.path.insert(0, str(SOURCE))
from search_engine import FileIndexer, FileManifest, FolderRegistry, IncrementalIndexer, VectorSearch

CHECKPOINT = "4bfda36b9ee2db640189615ccb2f3a26f709fbb8"


def dump(path, data):
    staging = path.with_suffix(path.suffix + ".part")
    staging.write_text(json.dumps(data, indent=2, ensure_ascii=False))
    staging.replace(path)


def index():
    manifest = json.loads((ROOT / "manifest.json").read_text())
    registry = FolderRegistry(ROOT / "folders_parallel.db")
    files = FileManifest(ROOT / "files_parallel.db")
    extractor = FileIndexer()
    extraction = {}
    original = extractor._extract_content

    def record(path, ext):
        start = time.perf_counter()
        print("EXTRACT START", Path(path).name, flush=True)
        cached = ROOT / "text" / (Path(path).stem + ".json")
        text = json.loads(cached.read_text())["content"]
        print("EXTRACT END", Path(path).name, len(text), round(time.perf_counter()-start, 2), flush=True)
        extraction[path] = dict(characters=len(text), extraction_s=time.perf_counter() - start,
                                at_100k_cap=len(text) == 100000)
        return text

    extractor._extract_content = record
    start = time.perf_counter()
    engine = VectorSearch(str(ROOT / "vectors_parallel"))
    model_load_s = time.perf_counter() - start
    vector_cache = {}
    def cached_batch(ids, documents, metadata):
        vectors = []
        for body, meta in zip(documents, metadata):
            pid = Path(meta["source"]).stem
            if pid not in vector_cache:
                stored = np.load(ROOT / "embeddings" / (pid + ".npz"))
                text = json.loads((ROOT / "text" / (pid + ".json")).read_text())["content"]
                assert stored["content_sha256"].item() == hashlib.sha256(text.encode()).hexdigest()
                vector_cache[pid] = stored["vectors"]
            vectors.append(vector_cache[pid][meta["chunk_index"]].tolist())
        engine.collection.upsert(ids=ids, documents=documents, metadatas=metadata, embeddings=vectors)
    engine._process_batch = cached_batch
    indexer = IncrementalIndexer(engine, extractor, files, registry)
    start = time.perf_counter()
    from download import FIELDS
    stats = {}
    active_time = 0.
    for field, _, target in FIELDS:
        while True:
            current = json.loads((ROOT / "manifest.json").read_text())
            selected = [paper for paper in current if paper["field"] == field]
            if len(selected) == target and all((ROOT / "embeddings" / (p["arxiv_id"] + ".npz")).exists() for p in selected):
                break
            time.sleep(5)
        field_start = time.perf_counter()
        fid = registry.add_folder(str((ROOT / "papers" / field).resolve()))
        stats[field] = indexer.index_folder(fid)
        active_time += time.perf_counter() - field_start
        print("INDEXED", field, stats[field], flush=True)
    indexed = files.get_all()
    report = dict(commit=CHECKPOINT, platform=platform.platform(), python=platform.python_version(),
                  cpus=os.cpu_count(), extraction_workers=extractor.workers,
                  batch_size=indexer.batch_size, model=engine.embedder.get_model_info(),
                  extraction_mode="Cached output of unchanged production PDFMiner extraction in four processes",
                  embedding_mode="Cached corpus embeddings from three parallel release encoder instances, batch size 32",
                  model_load_s=model_load_s, publication_s=active_time, wall_s_including_cache_wait=time.perf_counter() - start,
                  files=len(indexed), chunks=engine.collection.count(), stats=stats,
                  extraction=extraction,
                  versions={name: version(name) for name in ("chromadb", "fastembed", "onnxruntime", "pdfminer.six")},
                  peak_rss_mib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024)
    dump(ROOT / "indexing.json", report)
    assert len(indexed) == 100, f"Only {len(indexed)} of 100 extracted"
    print("INDEX COMPLETE", report["files"], report["chunks"], flush=True)


def measures(rows):
    positive = [r for r in rows if r["kind"] != "negative"]
    negative = [r for r in rows if r["kind"] == "negative"]
    def mean(values):
        return statistics.mean(values) if values else None
    return dict(positive_queries=len(positive), negative_queries=len(negative),
                hit1=mean([r["rank"] == 1 for r in positive]),
                hit5=mean([r["rank"] is not None and r["rank"] <= 5 for r in positive]),
                hit10=mean([r["rank"] is not None for r in positive]),
                mrr10=mean([1 / r["rank"] if r["rank"] else 0 for r in positive]),
                ndcg10=mean([1 / math.log2(r["rank"] + 1) if r["rank"] else 0 for r in positive]),
                positive_abstention=mean([not r["hits"] for r in positive]),
                negative_return_rate=mean([bool(r["hits"]) for r in negative]),
                mean_results=mean([len(r["hits"]) for r in rows]),
                p95_ms=sorted(r["latency_ms"] for r in rows)[math.ceil(.95 * len(rows)) - 1] if rows else None)


def evaluate():
    papers = json.loads((ROOT / "manifest.json").read_text())
    queries = json.loads((ROOT / "queries.json").read_text())
    # Freeze queries before retrieval and keep a hash in the results.
    queries_sha = hashlib.sha256((ROOT / "queries.json").read_bytes()).hexdigest()
    assert len(papers) == 100 and len(queries) == 230
    paper_ids = {paper["arxiv_id"] for paper in papers}
    assert all(query["target"] is None or query["target"] in paper_ids for query in queries)
    engine = VectorSearch(str(ROOT / "vectors_parallel"))
    registry = FolderRegistry(ROOT / "folders_parallel.db")
    manifest = FileManifest(ROOT / "files_parallel.db")
    engine.manifest, engine.folder_registry = manifest, registry
    totals = []
    thresholds = [.62, .70, .75, .80, .85, .90]
    for number, query in enumerate(queries):
        start = time.perf_counter()
        baseline = engine.search(query["query"], top_k=10, group_by_file=True)
        elapsed = 1000 * (time.perf_counter() - start)
        variants = {"release_hybrid": (baseline, elapsed)}
        terms = set(re.findall(r"[^\W_]+", query["query"].lower()))
        start = time.perf_counter()
        lexical_ids = manifest.lexical_hits(query["query"], 300)
        lexical = engine._fetch_lexical(lexical_ids, None, query["query"].lower()) if lexical_ids else {}
        strict, seen = [], set()
        for cid in lexical_ids:
            item = lexical.get(cid)
            if item and item["file_path"] not in seen:
                text = (item["filename"] + " " + item["content"]).lower()
                if terms and terms.issubset(re.findall(r"[^\W_]+", text)):
                    strict.append(item)
                    seen.add(item["file_path"])
        variants["word_match"] = (strict[:10], elapsed + 1000 * (time.perf_counter() - start))
        for threshold in thresholds:
            # Raw cosine threshold. Do not treat substring boosts as evidence.
            filtered = [item for item in baseline if item["base_score"] >= threshold
                        or item["id"] in lexical]
            variants[f"hybrid_cutoff_{threshold:.2f}"] = (filtered, elapsed)
        # Official BGE instruction for short-query-to-passage retrieval, with the
        # same passage index and ranking code as the release.
        plain_embed = engine.embedder.embed_text
        def instructed(text):
            return plain_embed("Represent this sentence for searching relevant passages: " + text)
        engine.embedder.embed_text = instructed
        try:
            start = time.perf_counter()
            hits = engine.search(query["query"], top_k=10, group_by_file=True)
            variants["query_instruction"] = (hits, 1000 * (time.perf_counter() - start))
        finally:
            engine.embedder.embed_text = plain_embed
        for variant, (hits, latency) in variants.items():
            hit_ids = [Path(item["file_path"]).stem for item in hits]
            target = query.get("target")
            rank = hit_ids.index(target) + 1 if target in hit_ids else None
            totals.append(dict(query_id=query["id"], field=query["field"], query=query["query"],
                               target=target, kind=query["kind"], split=query["split"],
                               negative_family=query.get("negative_family"),
                               variant=variant, rank=rank, latency_ms=latency,
                               hits=[dict(arxiv_id=pid, base_score=item["base_score"],
                                          display_score=item["similarity"], boosted=item["boosted"])
                                     for pid, item in zip(hit_ids, hits)]))
        if number % 10 == 0:
            dump(ROOT / "query_results.json", totals)
            print("EVALUATED", number + 1, "/", len(queries), flush=True)
    dump(ROOT / "query_results.json", totals)
    summary = {}
    for variant in sorted({r["variant"] for r in totals}):
        rows = [r for r in totals if r["variant"] == variant]
        summary[variant] = {split: measures([r for r in rows if r["split"] == split])
                            for split in ("development", "test")}
        summary[variant]["development_paraphrases"] = measures(
            [r for r in rows if r["split"] == "development" and r["kind"] == "paraphrase"])
        summary[variant]["by_kind_test"] = {kind: measures([r for r in rows if r["split"] == "test" and r["kind"] == kind])
                                            for kind in ("title", "paraphrase", "negative")}
        summary[variant]["by_field_test"] = {field: measures([r for r in rows if r["split"] == "test" and r["field"] == field])
                                             for field in sorted({p["field"] for p in papers})}
        summary[variant]["paraphrase_by_field_test"] = {
            field: measures([r for r in rows if r["split"] == "test" and
                             r["field"] == field and r["kind"] == "paraphrase"])
            for field in sorted({p["field"] for p in papers})}
        summary[variant]["negative_families_test"] = {
            family: measures([r for r in rows if r["split"] == "test" and
                              r["negative_family"] == family])
            for family in ("gibberish", "outside_corpus")}
    # Choose on development only. Never tune the cutoff using test outcomes.
    def objective(name):
        m = summary[name]["development"]
        return .5 * summary[name]["development_paraphrases"]["hit10"] + .5 * (1 - m["negative_return_rate"])
    chosen = max((f"hybrid_cutoff_{t:.2f}" for t in thresholds), key=objective)
    dump(ROOT / "summary.json", dict(query_file_sha256=queries_sha, source_commit=CHECKPOINT,
                                    selected_cutoff=chosen, variants=summary,
                                    peak_rss_mib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024))
    with (ROOT / "results.csv").open("w") as stream:
        writer = csv.DictWriter(stream, fieldnames=["query_id","field","kind","split","variant","rank","latency_ms","returned_files"])
        writer.writeheader()
        for row in totals:
            writer.writerow({k: row[k] for k in writer.fieldnames if k != "returned_files"} |
                            {"returned_files": len(row["hits"])})
    print("EVALUATION COMPLETE", chosen, flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("phase", choices=["index", "evaluate"])
    args = parser.parse_args()
    (index if args.phase == "index" else evaluate)()
