# ODF local search rules, version 1.0.4

This experiment uses the same indexed 100-paper corpus and frozen 230 queries as [the baseline evaluation](REPORT.md). It runs the current local app code against the saved index; it does not modify the released `linux-release` branch.

## Rules shown in the app

1. Retrieve candidates with BGE semantic search and SQLite FTS5. Combine the file rankings with reciprocal rank fusion.
2. Accept a whole-word phrase appearing in the filename or a passage. This avoids accepting `ai` merely because it occurs inside `paid`.
3. Otherwise require raw cosine similarity of at least 0.70 for queries with three or more tokens, or 0.80 for one- or two-token queries. Boosted display scores are never used for rejection.
4. For semantic matches, also require the raw cosine score to be within 0.04 of the strongest accepted match for that query. Exact whole-word phrase matches remain eligible. This removes much weaker alternatives when one paper is clearly ahead.
5. Ordinary one- and two-word queries search the first six chunks of PDFs, where title and abstract text usually appears; other file types remain fully searchable. Passage matches also need raw cosine similarity of at least 0.60 and must be within 0.04 of the best match. Exact identifiers containing digits search the full document, and exact filenames remain eligible. This prevents a single ordinary word in a PDF reference list from automatically passing the filter.
6. Show up to ten accepted files in a scrolling list. Each row says whether it matched the filename, the passage, or semantically, shows a snippet centered on the query word when available, and labels its cosine similarity percentage. This percentage is a similarity score, not an estimated chance of relevance. When none pass, show “No strong match.”

These values are specific to the present BGE model and test corpus. They are not calibrated probabilities of relevance. Matching a phrase does not prove the document answers a question.

## Results on the saved queries

| Query set | Known source in first 3 | Irrelevant queries returning files |
|---|---:|---:|
| Development: 45 paraphrases, 15 negatives | 45/45 | 0/15 |
| Test: 55 paraphrases, 15 negatives | 55/55 | 0/15 |

The source paper ranked first for 52/55 test paraphrases. The baseline without rejection returned files for 15/15 test negatives. The prior fixed 0.70 rule reduced that to 2/15 while retaining the known source for 55/55 paraphrases. With the relative-gap rule, the app would show 1.13 results per development paraphrase and 1.22 per test paraphrase on average. The example query about one mixture-of-experts checkpoint now shows only its known target (`2612.37744v1.pdf`).

**Interpretation:** The adaptive short-query rule was designed after inspecting this same dataset. Its zero negative returns are exploratory, not an independent held-out guarantee. Each positive query has only one known source paper; the other displayed papers have not been judged. More human-labeled short queries, misspellings, near-topic distractors and unseen corpora are needed before claiming better precision.

Evidence: [query-level results](new_rules_results.json), [baseline results](query_results.json), [evaluation method](README.md), [implementation patch](ui-preview-changes.patch).
