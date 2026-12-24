# ODF evaluation on 100 research papers

The [interactive visual report](visual-report.html) compares held-out retrieval and rejection results and lists the fixes supported by this evaluation.

## Corpus and protocol

Downloaded and verified 100 unique arXiv PDFs across 15 subject categories, totaling 492.7 MiB.
The frozen baseline is commit `4bfda36b9ee2db640189615ccb2f3a26f709fbb8`. The model is `BAAI/bge-small-en-v1.5`.
Each category contributes six or seven papers. Selection uses recent category results and removes cross-listed duplicates.

The 230 frozen queries contain 100 title lookups, 100 abstract-informed paraphrases, 15 gibberish strings and 15 everyday requests outside the selected topics.
Development uses 45 source papers and 15 negative queries. Test uses 55 different source papers and 15 negative queries.
All 100 papers remain searchable in both stages. The split separates tuning queries and their source-paper labels.

## Findings

BGE placed the intended paper first for 52 of 55 held-out paraphrases and within the top five for 55 of 55. The published pipeline returned files for 15 of 15 held-out negative queries.
The temporary all-query-word rule recovered 0 of 55 source papers. This rule is too restrictive as the default for semantic search on these queries.
A raw cosine cutoff of 0.70, selected on development queries, recovered 55 of 55 source papers and returned files for 2 of 15 negative queries. The per-query results identify the remaining false acceptances.
At 0.80, 0 of 15 negative test queries returned results, while 9 of 55 valid source papers were lost. This is a measurable rejection-versus-recovery tradeoff.
The earlier provisional 0.62 cutoff returned files for 8 of 15 held-out negative queries. The family table separates gibberish from everyday requests.
The BGE query instruction placed 53 of 55 source papers at rank 1, compared with 52 for the baseline. A small difference on this sample does not establish a general improvement.
These outcomes show useful source-paper ranking alongside weak rejection in the published system. They do not justify replacing the encoder with an SSM.

## Held-out retrieval results

A hit means the known source paper appeared in the result list. Other returned papers may also be relevant.
The table below reports the 55 held-out paraphrases. Negative return rate uses the 15 held-out negative queries. Lower is better for that column.

| Configuration | Source paper at rank 1 | Source paper in top 10 | MRR@10 | Negative queries returning files |
|---|---:|---:|---:|---:|
| Published hybrid | 94.5% | 100.0% | 0.973 | 100.0% |
| All query words | 0.0% | 0.0% | 0.000 | 0.0% |
| Hybrid + selected raw cutoff 0.70 | 94.5% | 100.0% | 0.973 | 13.3% |
| BGE query instruction | 96.4% | 100.0% | 0.982 | 100.0% |

The selected cutoff maximizes the average of development paraphrase Hit@10 and development negative rejection. Test outcomes do not choose the cutoff. Ties favor the lower cutoff in the predefined ascending list.

| Configuration | Held-out title Hit@10 | Paraphrase Hit@10 95% Wilson interval | p95 query latency |
|---|---:|---:|---:|
| Published hybrid | 100.0% | 93.5%–100.0% | 143.1 ms |
| All query words | 96.4% | 0.0%–6.5% | 150.3 ms |
| Hybrid + selected raw cutoff 0.70 | 100.0% | 93.5%–100.0% | 143.1 ms |
| BGE query instruction | 100.0% | 93.5%–100.0% | 148.8 ms |

Latency is measured in one sequential traversal of the fixed query order. It includes query embedding and retrieval. Cutoff filtering reuses the baseline search and has the baseline latency estimate.

## Test results by field

Each field has only three or four held-out paraphrases, so per-field rates have substantial uncertainty.

| Field | Downloaded papers | Test paraphrases | Published Hit@10 | Selected-cutoff Hit@10 | Word-match Hit@10 |
|---|---:|---:|---:|---:|---:|
| astronomy | 7 | 4 | 100.0% | 100.0% | 0.0% |
| chemistry | 7 | 4 | 100.0% | 100.0% | 0.0% |
| ecology | 7 | 4 | 100.0% | 100.0% | 0.0% |
| economics | 6 | 3 | 100.0% | 100.0% | 0.0% |
| electrical engineering | 7 | 4 | 100.0% | 100.0% | 0.0% |
| finance | 6 | 3 | 100.0% | 100.0% | 0.0% |
| fluid dynamics | 7 | 4 | 100.0% | 100.0% | 0.0% |
| geophysics | 6 | 3 | 100.0% | 100.0% | 0.0% |
| machine learning | 7 | 4 | 100.0% | 100.0% | 0.0% |
| materials science | 7 | 4 | 100.0% | 100.0% | 0.0% |
| medical physics | 7 | 4 | 100.0% | 100.0% | 0.0% |
| molecular biology | 6 | 3 | 100.0% | 100.0% | 0.0% |
| neuroscience | 7 | 4 | 100.0% | 100.0% | 0.0% |
| optics | 7 | 4 | 100.0% | 100.0% | 0.0% |
| statistics | 6 | 3 | 100.0% | 100.0% | 0.0% |

## Rejection tradeoff

| Raw cosine cutoff | Development paraphrase Hit@10 | Development negative return rate | Test paraphrase Hit@10 | Test negative return rate |
|---|---:|---:|---:|---:|
| 0.62 | 100.0% | 26.7% | 100.0% | 53.3% |
| 0.70 | 100.0% | 6.7% | 100.0% | 13.3% |
| 0.75 | 93.3% | 0.0% | 96.4% | 6.7% |
| 0.80 | 80.0% | 0.0% | 83.6% | 0.0% |
| 0.85 | 55.6% | 0.0% | 36.4% | 0.0% |
| 0.90 | 8.9% | 0.0% | 1.8% | 0.0% |

## Negative query families

| Configuration | Gibberish return rate | Out-of-scope request return rate |
|---|---:|---:|
| Published hybrid | 100.0% | 100.0% |
| All query words | 0.0% | 0.0% |
| Hybrid + selected raw cutoff 0.70 | 28.6% | 0.0% |
| BGE query instruction | 100.0% | 100.0% |

## Ingestion and resources

- Successfully extracted and indexed 100 PDFs into 9,956 passages.
- 40 of 100 papers reached the application's 100,000-character extraction cap.
- The source code uses approximately 1,000-character chunks with 100-character overlap.
- 55 of 9,956 chunks (0.55%) exceed 512 tokens before truncation. Mean length is 232.0 tokens and the maximum is 742.
- The resumed four-process extraction run took 421.1 seconds and reused previously completed caches.
- Three-process offline corpus embedding took 1246.0 seconds.
- Publishing cached text and vectors took 88.4 seconds.
- Query-process peak RSS was 397.6 MiB.
- Machine reported 12 logical CPUs and platform `Linux-6.17.0-40-generic-x86_64-with-glibc2.39`.

These are separate offline stages. They do not establish end-to-end throughput or combined memory use for the desktop application's default threaded indexer. Initial interrupted indexing attempts are excluded from the completed run.

## Examples from the test set

**Query** — Combine stochastic models of the same process to estimate interacting rare event pathways.

Known source — Reusing Stochastic Models: Path Experts, Their Interaction, and Competing Instantons. Published rank — 2.

**Query** — Explain how weakened coupling can create internal alternatives while a collective state remains stable.

Known source — The other side of plasticity: when change turns inside. Published rank — 2.

**Query** — Predict molecular energy second derivatives at large atom counts using self distillation.

Known source — Scaling Hessian Interatomic Potentials via Self-Distillation. Published rank — 2.

**Query** — asdfghjkl

Published result — Rethinking Isotropic Resampling: Training-Free Native-Grid Segmentation of Thick-Slice Brain Tumor MRI.

**Query** — qwertyuiop

Published result — Correlation structures in English through the lens of large language models.

**Query** — zxqv 99713 plmnb

Published result — Fast evaluation of spherical harmonic models at scattered points in a spherical shell.

## Interpretation limits

- This is known-item retrieval with one source-paper label per positive query. It does not measure exhaustive result precision or prove that every other returned file is irrelevant.
- Queries and labels were authored by the evaluation assistant from author abstracts and titles. The labels have not received independent human relevance judgments.
- Nonsense and ordinary requests test rejection on this corpus. They do not establish perfect rejection for every possible query.
- Title queries are an easy control and must be interpreted separately from paraphrases.
- Most positive queries are detailed paraphrases. Short ambiguous queries and misspellings need separate evaluation.
- The corpus is an English arXiv convenience sample. It does not measure OCR, multilingual queries or all scientific fields.
- Score thresholds are corpus-specific. A stronger threshold can remove genuinely relevant papers.
- The word-match comparator requires all query tokens within the filename plus one passage. This is stricter than ordinary BM25 and can reject valid paraphrases.
- Query instruction is the only encoder-input variation tested. This run does not compare BGE with an SSM or another embedding checkpoint.
- Parallel corpus preparation uses the same encoder, source text and chunker. Its batching can differ at document boundaries from the desktop pipeline.

## Evidence files

See [paper sources](papers.csv), [queries and labels](queries.json), [per-query results](results.csv), [rankings and raw scores](query_results.json), [aggregate results](summary.json), and [reproduction instructions](README.md).

Source access uses the [arXiv API](https://info.arxiv.org/help/api/user-manual.html). The exact PDF URLs and versions are preserved in [manifest.json](manifest.json).
