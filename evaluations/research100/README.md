# ODF research paper evaluation

Open [the interactive visual report](visual-report.html) for the held-out search tradeoff and prioritized fixes, or [the detailed report](REPORT.md) for the full protocol and results.

The later [local 1.0.4 search-rule experiment](NEW_RULES.md) records the app changes separately from the frozen release baseline. The [advanced retrieval comparison](ADVANCED_COMPARISON.md) tests BM25 title/abstract indexing, dense fusion, and a local ONNX cross-encoder against the current app guardrail.

The corpus contains 100 arXiv PDFs across 15 subject categories, with six or seven papers per category. The manifest records titles, author abstracts, categories, PDF URLs, versions, byte counts and SHA-256 checksums. Papers were selected from the newest available results in each category, with cross-listed duplicates removed.

## Evaluated software

The baseline is ODF commit `4bfda36b9ee2db640189615ccb2f3a26f709fbb8` from `linux-release`. A frozen source copy is kept locally in `source/`. The application checkout was in an interrupted rebase when this evaluation began.

The runtime uses the locally cached BGE-small-en-v1.5 model, PDFMiner extraction, approximately 1,000-character chunks with 100-character overlap, ChromaDB cosine search, SQLite FTS5 and reciprocal rank fusion. Corpus filenames are arXiv IDs rather than paper titles. Production document data is separate from this evaluation's databases.

PDFMiner output is cached with the same extraction and cleanup functions as the baseline. The cache includes the application's 100,000-character text limit per file. Separate worker processes prepare text before embedding to avoid repeated parsing during experiments. Corpus embeddings are prepared in three processes using the same release encoder and its 32-passage embedding batches. Publication time excludes PDF extraction and embedding. The initial threaded attempts and their logs are retained locally for diagnosing resource contention.

## Query design

`queries.json` contains 230 queries written and frozen before retrieval.

- 100 full-title lookups provide a positive control.
- 100 manually authored paraphrases describe the paper's subject or method using its author abstract.
- 15 gibberish queries and 15 everyday requests outside the selected topics check whether the system returns results when it should abstain.

The first three papers in each field form the development set, giving 45 development papers and 55 test papers. Each paper contributes a title lookup and a paraphrase. Negative queries are split evenly between development and test sets.

Each positive query has one known source-paper label. Other papers can also be relevant. Hit@k, reciprocal rank and nDCG therefore measure recovery of that known paper. These labels do not support an exhaustive precision measurement for every result. The paraphrases and negative labels are authored by the evaluation assistant. They have not received independent human relevance judgments.

This is an English arXiv convenience sample. It does not measure scanned document OCR, Hindi or Marathi search, or performance across all research literature. Field labels follow arXiv categories, and interdisciplinary papers can overlap in subject matter.

## Compared configurations

- Published hybrid search without a rejection cutoff.
- All-query-word matching across a filename and one indexed passage, approximating the latest preview default.
- Post-filtering the baseline's ten candidates at raw cosine cutoffs of 0.62, 0.70, 0.75, 0.80, 0.85 and 0.90, with verified lexical hits retained.
- The published hybrid retrieval pipeline with BGE's recommended short-query instruction.

The cutoff is selected using development queries only, maximizing the mean of paraphrase Hit@10 and negative-query rejection rate. Title controls do not choose the threshold. Ties favor the lower cutoff in the predefined ascending list. The test set is reserved for reporting the chosen setting's performance.

Score cutoffs are applied to raw cosine scores. Substring boosts and displayed scores are retained in the per-query evidence, so they can be inspected separately. Filtered results are limited to the baseline candidate set. Latencies are from one traversal of the fixed query order and may be affected by caching and other system activity.

## Reproduce locally

Use the existing project virtual environment with the dependencies required by the frozen source. The PDF collector uses sequential requests with a delay and caches metadata responses.

```bash
venv/bin/python evaluations/research100/download.py
OPENBLAS_NUM_THREADS=1 HF_HUB_OFFLINE=1 venv/bin/python evaluations/research100/extract.py
venv/bin/python evaluations/research100/make_queries.py
OPENBLAS_NUM_THREADS=1 TOKENIZERS_PARALLELISM=false HF_HUB_OFFLINE=1 venv/bin/python evaluations/research100/embed_corpus.py
OPENBLAS_NUM_THREADS=1 TOKENIZERS_PARALLELISM=false HF_HUB_OFFLINE=1 venv/bin/python evaluations/research100/evaluate.py index
OPENBLAS_NUM_THREADS=1 TOKENIZERS_PARALLELISM=false HF_HUB_OFFLINE=1 venv/bin/python evaluations/research100/evaluate.py evaluate
```

`make_queries.py` uses the saved paraphrases. Changing them creates a different evaluation. Keep the query-file checksum with the report.

## Data and evidence

- `manifest.json` lists the 100 downloaded papers and source URLs.
- `queries.json` contains queries, labels and development/test assignments.
- `extraction.json` records extraction character counts, timings and truncation flags.
- `chunk_audit.json` measures character chunks with the cached BGE tokenizer.
- `model_artifacts.json` records checksums of the cached model files.
- `embedding.json` records parallel corpus preparation.
- `indexing.json` records model, dependency versions, chunk count and publication configuration.
- `summary.json` contains aggregate and per-field metrics.
- `query_results.json` contains each returned paper, its scores, label rank and latency.
- `results.csv` provides query-level results for spreadsheet analysis.

The downloaded PDFs, extracted text, frozen source and evaluation indexes are local artifacts excluded by this directory's `.gitignore`.
