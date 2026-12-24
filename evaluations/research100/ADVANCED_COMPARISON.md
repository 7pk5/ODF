# ODF advanced retrieval comparison

## What was tested

This is a local, free-model experiment on the frozen 100-paper, 9,956-passage corpus. It evaluates 100 abstract-informed paraphrases and 30 negative queries: 45 paraphrases and 15 negatives for development, 55 paraphrases and 15 negatives for test. Full-title lookups were excluded because they are an easier task. All 100 papers stayed searchable in both splits.

- **ODF 1.0.4:** current BGE-small + SQLite FTS5/RRF and its display guardrail.
- **ODF + metadata BM25 boost:** keep only ODF-accepted files, then reorder them with title/abstract BM25 rank. Weight 2 was selected on development queries; this cannot introduce a new file.
- **BGE dense only:** cached BGE-small query embedding, top 80 Chroma passages, grouped by file.
- **BM25 title + abstract:** SQLite FTS5 over the 100 source titles and author abstracts; OR matching of meaningful query words, with title weight 5.
- **Dense + BM25:** first 20 file candidates from each retriever, combined with reciprocal rank fusion (constant 60).
- **MiniLM rerank:** the first 20 fused papers rescored with the local ONNX `Xenova/ms-marco-MiniLM-L-6-v2` cross-encoder on title plus abstract.
- **Rerank + cutoff:** same ranking, but returns no files when its best cross-encoder score falls below a cutoff selected using development paraphrase acceptance and negative rejection only.

The BM25/reranker title and abstract fields are an **experimental new index design**, not content currently stored as dedicated fields in ODF's production search index.
† The metadata-boost latency is an **additive estimate** from separately measured ODF and BM25 times, not a new end-to-end timing.

## Test split (not used to choose the cutoff)

| Method | Known paper #1 / 55 | Top 3 / 55 | Top 10 / 55 | MRR@10 | Negatives returning files / 15 | p50 ms | p95 ms |
|---|---:|---:|---:|---:|---:|---:|---:|
| ODF 1.0.4 guardrail | 52 | 55 | 55 | 0.973 | 0 | 125.7 | 232.2 |
| ODF + metadata BM25 boost† | 55 | 55 | 55 | 1.000 | 0 | 126.4 | 232.7 |
| BGE dense only | 52 | 55 | 55 | 0.973 | 15 | 40.9 | 49.6 |
| BM25 title + abstract | 54 | 54 | 54 | 0.982 | 8 | 0.7 | 1.0 |
| Dense + BM25 (RRF) | 53 | 54 | 55 | 0.976 | 15 | 41.7 | 50.8 |
| Hybrid + MiniLM rerank | 54 | 55 | 55 | 0.991 | 15 | 2004.9 | 2259.2 |
| Hybrid + rerank + dev cutoff | 54 | 54 | 54 | 0.982 | 0 | 2004.9 | 2259.2 |

## Development split (cutoff selection only)

| Method | Known paper #1 / 45 | Top 10 / 45 | Negatives returning files / 15 |
|---|---:|---:|---:|
| ODF 1.0.4 guardrail | 44 | 45 | 0 |
| ODF + metadata BM25 boost† | 45 | 45 | 0 |
| BGE dense only | 44 | 45 | 15 |
| BM25 title + abstract | 44 | 45 | 7 |
| Dense + BM25 (RRF) | 44 | 45 | 15 |
| Hybrid + MiniLM rerank | 45 | 45 | 15 |
| Hybrid + rerank + dev cutoff | 45 | 45 | 0 |

## Known-paper rank-1 changes from the metadata boost

| Query ID | Current first file | Known paper moved to first |
|---|---|---|
| 2612.37301v1_paraphrase | 2612.36675v1 | 2612.37301v1 |
| 2612.37413v1_paraphrase | 2612.37466v1 | 2612.37413v1 |
| 2612.36853v1_paraphrase | 2612.35451v1 | 2612.36853v1 |

## Negative-query families in the test split

| Method | Gibberish returned / 7 | Outside-corpus requests returned / 8 |
|---|---:|---:|
| ODF 1.0.4 guardrail | 0 | 0 |
| ODF + metadata BM25 boost† | 0 | 0 |
| BGE dense only | 7 | 8 |
| BM25 title + abstract | 0 | 8 |
| Dense + BM25 (RRF) | 7 | 8 |
| Hybrid + MiniLM rerank | 7 | 8 |
| Hybrid + rerank + dev cutoff | 0 | 0 |

## Short-query examples (exploratory, no exhaustive judgments)

| Query | Current ODF top files | BM25 top files | Reranked top files |
|---|---|---|---|
| ai | 2612.30728v1 | 2612.30728v1, 2612.32021v1, 2612.31948v1 | 2612.32021v1, 2612.30728v1, 2612.37301v1 |
| brain | 2612.37204v1 | 2612.37204v1, 2612.37565v1 | 2612.37204v1, 2612.37608v1, 2612.37565v1 |
| checkpoint | 2612.37744v1 | 2612.37744v1 | 2612.37744v1, 2612.37371v1, 2612.36171v1 |
| biology | 2612.33813v1, 2612.35282v1, 2612.37608v1 | — | 2612.37608v1, 2612.35282v1, 2612.37480v1 |
| climate | 2612.34406v1 | — | 2612.34406v1, 2612.33614v1, 2612.37116v1 |

## Cost and interpretation

- Development-selected reranker score cutoff: `-5.9421` (a raw model score, not a probability).
- Peak process RSS during this run: 973.3 MiB. Latency figures are from one sequential local run and include embedding or reranking as applicable; they do not measure cold startup or indexing time.
- The local MiniLM ONNX cache occupies about 88 MiB in `reranker_cache/` on this machine; reranking was tested on CPU.
- Each positive query has **one known source paper**. Hit@k and MRR measure recovery of that paper. They cannot establish precision among the other results or prove that a lower-ranked paper is irrelevant.
- The paraphrases were authored from the same abstracts indexed by BM25 and read by the reranker. This can favor title/abstract methods. The test papers were separate from development papers, but the corpus and query design are still a convenience sample without independent human judgments.
- A reranker can only reorder its candidate pool. If the known paper is absent from the fused top 20, it cannot recover it. Candidate recall and reranker precision must therefore be compared separately.
- The rejection cutoff was selected after viewing development labels; do not treat the test result as proof of zero false positives on future user queries.
- SSM/Mamba and ColBERT were not benchmarked here. An architecture name alone is not a retrieval model; a specific local checkpoint, index, and comparable CPU budget would be needed. ColBERT also adds token-level index storage, so it is a later experiment after the cheaper candidates.

## Decision rule for ODF

Prototype title/abstract BM25 as a **reordering signal for ODF-accepted files** first. On this test it improves known-paper rank 1 while preserving the measured top-10 recovery and negative rejection. It requires a reliable title/abstract extraction path for arbitrary user PDFs; these test queries were authored from abstracts, so validate it on independent queries before making it a default.

The reranker with the development cutoff reached 54/55 at rank 1 but 54/55 at rank 10 and took about 2.0 seconds per query. This is weaker than the metadata-boost tradeoff in this run.

The installable opening-text version was subsequently checked with ODF's actual
extracted passages. It reached 54/55 at rank one on the held-out split, with
55/55 in the top ten and zero irrelevant-query returns. The earlier 55/55 result
used arXiv-supplied abstracts, which arbitrary local files do not have. See
[the opening-text app check](OPENING_TEXT_PROTOTYPE.md).

For the next experiment, remove the current 100,000-character PDF extraction cap and use token-aware, section-aware chunks. That issue affected 40/100 papers in the earlier audit. Then repeat this comparison on independent queries with multiple relevance labels per query.

## Evidence and reproduction

- [Per-query rankings, scores and timings](advanced_comparison.json)
- [Spreadsheet-friendly per-query results](advanced_query_results.csv)
- [Benchmark script](advanced_compare.py) and [frozen queries](queries.json)
- [Original corpus and chunk audit](REPORT.md)
- [FastEmbed ONNX reranker implementation](https://github.com/qdrant/fastembed/blob/main/fastembed/rerank/cross_encoder/onnx_text_cross_encoder.py)
- [MiniLM ONNX model](https://huggingface.co/Xenova/ms-marco-MiniLM-L-6-v2)
- [BEIR benchmark context](https://arxiv.org/abs/2104.08663)
- [ColBERTv2 storage and late-interaction tradeoff](https://arxiv.org/abs/2112.01488)

For a first run with internet access, cache the free model using `venv/bin/python -c "from fastembed.rerank.cross_encoder import TextCrossEncoder; TextCrossEncoder('Xenova/ms-marco-MiniLM-L-6-v2', cache_dir='evaluations/research100/reranker_cache', cuda=False)"`. Then run `HF_HUB_OFFLINE=1 TOKENIZERS_PARALLELISM=false OPENBLAS_NUM_THREADS=1 venv/bin/python evaluations/research100/advanced_compare.py` and `venv/bin/python evaluations/research100/advanced_report.py`.
