# Opening-text retrieval prototype

ODF 1.0.5 adds a local SQLite FTS5 index of each file's first two extracted
passages. Search first runs the existing semantic/keyword retrieval and relevance
filter. It then uses BM25 on opening text to **reorder only accepted files**.
Files rejected by the relevance filter cannot enter the result list. Existing
manifests backfill this index from locally stored passage text at startup;
new, changed, and removed files update it with the normal manifest transaction.
This uses SQLite already included in ODF and no paid service or new model.

## Test design and result

The frozen corpus has 100 downloaded research PDFs across 15 fields, with 100
assistant-authored paraphrase queries and 30 irrelevant queries. The development
split has 45 relevant and 15 irrelevant queries. The held-out split has 55
relevant and 15 irrelevant queries from separate source papers. We selected the
first two passages and rank-fusion weight 2 on development queries only. The
app-level check ran all 130 queries through ODF's actual search method with the
old index, manifest migration, and new ranking step.

| Held-out result | ODF 1.0.4 | ODF 1.0.5 opening text |
|---|---:|---:|
| Intended paper at rank 1 | 52/55 | **54/55** |
| Intended paper in top 10 | 55/55 | 55/55 |
| Irrelevant queries returning files | 0/15 | 0/15 |

All accepted file sets were identical to the frozen 1.0.4 results. The new
check measured 104 ms median on the held-out queries, but that timing is from
a separate run and is **not** evidence of a speed improvement over 1.0.4.
The comparison using arXiv's supplied abstracts scored 55/55 at rank 1;
those abstracts are unavailable for arbitrary local files, so that result
is not a valid estimate for the installed app.

## Limits and next check

These queries were written by an assistant from source abstracts, which may
favor opening text. Each query has one labeled source paper; other relevant
papers could be counted as errors. Forty PDFs hit ODF's 100,000-character
extraction cap in the earlier audit. Test on independent user-written queries,
multiple relevance labels, and a larger personal corpus before treating these
numbers as general search accuracy. The 1.0.5 change improves ordering but
does not solve missing content or false positives outside this test set.

Reproduce with `HF_HUB_OFFLINE=1 venv/bin/python
evaluations/research100/verify_opening_text_app.py` from the repository root.
See [query-level app results](opening_text_app_results.json),
[prototype parameter sweep](opening_text_results.json), and
[the broader method comparison](ADVANCED_COMPARISON.md).
