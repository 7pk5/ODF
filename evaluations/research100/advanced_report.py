"""Render advanced_comparison.json as a human-readable report and CSV."""

import csv
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent
data = json.loads((ROOT / "advanced_comparison.json").read_text())
stats = data["summary"]
protocol = data["protocol"]
protocol["reranker_cache"] = "evaluations/research100/reranker_cache"

# Reorder only files already accepted by ODF. Choose a BM25 rank weight using
# development papers; keep the current acceptance/rejection decision intact.
weights = (0, .1, .25, .5, 1, 2, 5)
dev_positive = [q for q in data["queries"]
                if q["split"] == "development" and q["kind"] == "paraphrase"]


def boost_files(query, weight):
    current, bm25 = query["current"], query["bm25"]
    def score(pid):
        value = 1 / (60 + current.index(pid) + 1)
        if pid in bm25:
            value += weight / (60 + bm25.index(pid) + 1)
        return value
    return sorted(current, key=lambda pid: (-score(pid), current.index(pid)))


def dev_rank1(weight):
    return sum(boost_files(row, weight)[:1] == [row["target"]] for row in dev_positive)


weight = max(weights, key=lambda value: (dev_rank1(value), -value))
protocol["metadata_boost_weight_dev_only"] = weight
for row in data["queries"]:
    row["current_bm25_boost"] = boost_files(row, weight)
    # Measured components, additive estimate for the combined path.
    row["times_ms"]["current_bm25_boost"] = (row["times_ms"]["current"] +
                                               row["times_ms"]["bm25"])


def percentile(values, fraction):
    values = sorted(values)
    return values[round((len(values) - 1) * fraction)]


for split in ("development", "test"):
    positive = [row for row in data["queries"]
                if row["split"] == split and row["kind"] == "paraphrase"]
    negative = [row for row in data["queries"]
                if row["split"] == split and row["kind"] == "negative"]
    ranks = [(row["current_bm25_boost"].index(row["target"]) + 1)
             if row["target"] in row["current_bm25_boost"] else None for row in positive]
    latency = [row["times_ms"]["current_bm25_boost"] for row in positive + negative]
    stats[split]["current_bm25_boost"] = {
        "hit_1": sum(rank == 1 for rank in ranks),
        "hit_3": sum(rank is not None and rank <= 3 for rank in ranks),
        "hit_10": sum(rank is not None for rank in ranks),
        "mrr_10": round(sum(1 / rank for rank in ranks if rank) / len(ranks), 4),
        "positive_count": len(positive),
        "negative_returns": sum(bool(row["current_bm25_boost"]) for row in negative),
        "negative_count": len(negative),
        "p50_ms": round(percentile(latency, .5), 1),
        "p95_ms": round(percentile(latency, .95), 1),
        "latency_is_additive_estimate": True,
    }

(ROOT / "advanced_comparison.json").write_text(json.dumps(data, indent=2))
names = {
    "current": "ODF 1.0.4 guardrail",
    "current_bm25_boost": "ODF + metadata BM25 boost†",
    "dense": "BGE dense only",
    "bm25": "BM25 title + abstract",
    "hybrid": "Dense + BM25 (RRF)",
    "reranked": "Hybrid + MiniLM rerank",
    "reranked_gated": "Hybrid + rerank + dev cutoff",
}

with (ROOT / "advanced_query_results.csv").open("w", newline="") as out:
    columns = ["query_id", "split", "kind", "query", "target", "method",
               "target_rank", "negative_returned", "latency_ms", "top_3"]
    writer = csv.DictWriter(out, fieldnames=columns)
    writer.writeheader()
    for query in data["queries"]:
        for method in names:
            files = query[method]
            writer.writerow({
                "query_id": query["id"], "split": query["split"],
                "kind": query["kind"], "query": query["query"],
                "target": query["target"] or "", "method": method,
                "target_rank": files.index(query["target"]) + 1 if query["target"] in files else "",
                "negative_returned": int(bool(files)) if query["kind"] == "negative" else "",
                "latency_ms": round(query["times_ms"][method], 2),
                "top_3": "; ".join(files[:3]),
            })

lines = [
    "# ODF advanced retrieval comparison",
    "",
    "## What was tested",
    "",
    "This is a local, free-model experiment on the frozen 100-paper, 9,956-passage corpus. "
    "It evaluates 100 abstract-informed paraphrases and 30 negative queries: 45 paraphrases "
    "and 15 negatives for development, 55 paraphrases and 15 negatives for test. "
    "Full-title lookups were excluded because they are an easier task. All 100 papers stayed "
    "searchable in both splits.",
    "",
    "- **ODF 1.0.4:** current BGE-small + SQLite FTS5/RRF and its display guardrail.",
    f"- **ODF + metadata BM25 boost:** keep only ODF-accepted files, then reorder them with title/abstract BM25 rank. Weight {weight:g} was selected on development queries; this cannot introduce a new file.",
    "- **BGE dense only:** cached BGE-small query embedding, top 80 Chroma passages, grouped by file.",
    "- **BM25 title + abstract:** SQLite FTS5 over the 100 source titles and author abstracts; OR matching of meaningful query words, with title weight 5.",
    "- **Dense + BM25:** first 20 file candidates from each retriever, combined with reciprocal rank fusion (constant 60).",
    "- **MiniLM rerank:** the first 20 fused papers rescored with the local ONNX `Xenova/ms-marco-MiniLM-L-6-v2` cross-encoder on title plus abstract.",
    "- **Rerank + cutoff:** same ranking, but returns no files when its best cross-encoder score falls below a cutoff selected using development paraphrase acceptance and negative rejection only.",
    "",
    "The BM25/reranker title and abstract fields are an **experimental new index design**, "
    "not content currently stored as dedicated fields in ODF's production search index.",
    "† The metadata-boost latency is an **additive estimate** from separately measured ODF and BM25 times, not a new end-to-end timing.",
    "",
    "## Test split (not used to choose the cutoff)",
    "",
    "| Method | Known paper #1 / 55 | Top 3 / 55 | Top 10 / 55 | MRR@10 | Negatives returning files / 15 | p50 ms | p95 ms |",
    "|---|---:|---:|---:|---:|---:|---:|---:|",
]

for key, name in names.items():
    row = stats["test"][key]
    lines.append(f"| {name} | {row['hit_1']} | {row['hit_3']} | {row['hit_10']} | "
                 f"{row['mrr_10']:.3f} | {row['negative_returns']} | "
                 f"{row['p50_ms']:.1f} | {row['p95_ms']:.1f} |")

lines.extend([
    "",
    "## Development split (cutoff selection only)",
    "",
    "| Method | Known paper #1 / 45 | Top 10 / 45 | Negatives returning files / 15 |",
    "|---|---:|---:|---:|",
])
for key, name in names.items():
    row = stats["development"][key]
    lines.append(f"| {name} | {row['hit_1']} | {row['hit_10']} | {row['negative_returns']} |")

changed = [row for row in data["queries"]
           if row["split"] == "test" and row["kind"] == "paraphrase"
           and row["current"][:1] != [row["target"]]
           and row["current_bm25_boost"][:1] == [row["target"]]]
lines.extend([
    "",
    "## Known-paper rank-1 changes from the metadata boost",
    "",
    "| Query ID | Current first file | Known paper moved to first |",
    "|---|---|---|",
])
for row in changed:
    lines.append(f"| {row['id']} | {row['current'][0] if row['current'] else '—'} | {row['target']} |")

test_negative = [row for row in data["queries"]
                 if row["split"] == "test" and row["kind"] == "negative"]
gibberish = [row for row in test_negative if row["negative_family"] == "gibberish"]
outside = [row for row in test_negative if row["negative_family"] == "outside_corpus"]
lines.extend([
    "",
    "## Negative-query families in the test split",
    "",
    "| Method | Gibberish returned / 7 | Outside-corpus requests returned / 8 |",
    "|---|---:|---:|",
])
for key, name in names.items():
    lines.append(f"| {name} | {sum(bool(row[key]) for row in gibberish)} | "
                 f"{sum(bool(row[key]) for row in outside)} |")

lines.extend([
    "",
    "## Short-query examples (exploratory, no exhaustive judgments)",
    "",
    "| Query | Current ODF top files | BM25 top files | Reranked top files |",
    "|---|---|---|---|",
])
for case in data["short_cases"]:
    lines.append("| " + " | ".join([
        case["query"], ", ".join(case["current"][:3]) or "—",
        ", ".join(case["bm25"][:3]) or "—",
        ", ".join(case["reranked"][:3]) or "—",
    ]) + " |")

lines.extend([
    "",
    "## Cost and interpretation",
    "",
    f"- Development-selected reranker score cutoff: `{protocol['reranker_cutoff_dev_only']:.4f}` "
    "(a raw model score, not a probability).",
    f"- Peak process RSS during this run: {protocol['peak_process_rss_mib']:.1f} MiB. "
    "Latency figures are from one sequential local run and include embedding or reranking as applicable; "
    "they do not measure cold startup or indexing time.",
    "- The local MiniLM ONNX cache occupies about 88 MiB in `reranker_cache/` on this machine; reranking was tested on CPU.",
    "- Each positive query has **one known source paper**. Hit@k and MRR measure recovery of that paper. "
    "They cannot establish precision among the other results or prove that a lower-ranked paper is irrelevant.",
    "- The paraphrases were authored from the same abstracts indexed by BM25 and read by the reranker. "
    "This can favor title/abstract methods. The test papers were separate from development papers, "
    "but the corpus and query design are still a convenience sample without independent human judgments.",
    "- A reranker can only reorder its candidate pool. If the known paper is absent from the fused top 20, "
    "it cannot recover it. Candidate recall and reranker precision must therefore be compared separately.",
    "- The rejection cutoff was selected after viewing development labels; do not treat the test result "
    "as proof of zero false positives on future user queries.",
    "- SSM/Mamba and ColBERT were not benchmarked here. An architecture name alone is not a retrieval model; a specific local checkpoint, index, and comparable CPU budget would be needed. ColBERT also adds token-level index storage, so it is a later experiment after the cheaper candidates.",
    "",
    "## Decision rule for ODF",
    "",
])
current = stats["test"]["current"]
boosted = stats["test"]["current_bm25_boost"]
advanced = stats["test"]["reranked_gated"]
if boosted["hit_1"] > current["hit_1"] and boosted["hit_10"] == current["hit_10"] and boosted["negative_returns"] == current["negative_returns"]:
    conclusion = "Prototype title/abstract BM25 as a **reordering signal for ODF-accepted files** first. On this test it improves known-paper rank 1 while preserving the measured top-10 recovery and negative rejection. It requires a reliable title/abstract extraction path for arbitrary user PDFs; these test queries were authored from abstracts, so validate it on independent queries before making it a default."
elif advanced["hit_1"] > current["hit_1"] and advanced["hit_10"] == current["hit_10"] and advanced["negative_returns"] <= current["negative_returns"]:
    conclusion = "Prototype the reranker behind an optional local setting, then collect independent relevance labels before defaulting to it."
else:
    conclusion = "Keep current ODF as the default until a candidate improves rank without losing known papers or negative rejection on independent queries."
lines.extend([
    conclusion,
    "",
    f"The reranker with the development cutoff reached {advanced['hit_1']}/55 at rank 1 but {advanced['hit_10']}/55 at rank 10 and took about {advanced['p50_ms']/1000:.1f} seconds per query. This is weaker than the metadata-boost tradeoff in this run.",
    "",
    "For the next experiment, remove the current 100,000-character PDF extraction cap and use token-aware, "
    "section-aware chunks. That issue affected 40/100 papers in the earlier audit. Then repeat this "
    "comparison on independent queries with multiple relevance labels per query.",
    "",
    "## Evidence and reproduction",
    "",
    "- [Per-query rankings, scores and timings](advanced_comparison.json)",
    "- [Spreadsheet-friendly per-query results](advanced_query_results.csv)",
    "- [Benchmark script](advanced_compare.py) and [frozen queries](queries.json)",
    "- [Original corpus and chunk audit](REPORT.md)",
    "- [FastEmbed ONNX reranker implementation](https://github.com/qdrant/fastembed/blob/main/fastembed/rerank/cross_encoder/onnx_text_cross_encoder.py)",
    "- [MiniLM ONNX model](https://huggingface.co/Xenova/ms-marco-MiniLM-L-6-v2)",
    "- [BEIR benchmark context](https://arxiv.org/abs/2104.08663)",
    "- [ColBERTv2 storage and late-interaction tradeoff](https://arxiv.org/abs/2112.01488)",
    "",
    "For a first run with internet access, cache the free model using "
    "`venv/bin/python -c \"from fastembed.rerank.cross_encoder import TextCrossEncoder; "
    "TextCrossEncoder('Xenova/ms-marco-MiniLM-L-6-v2', "
    "cache_dir='evaluations/research100/reranker_cache', cuda=False)\"`. "
    "Then run `HF_HUB_OFFLINE=1 TOKENIZERS_PARALLELISM=false "
    "OPENBLAS_NUM_THREADS=1 venv/bin/python evaluations/research100/advanced_compare.py` "
    "and `venv/bin/python evaluations/research100/advanced_report.py`.",
])
(ROOT / "ADVANCED_COMPARISON.md").write_text("\n".join(lines) + "\n")
print(ROOT / "ADVANCED_COMPARISON.md")
