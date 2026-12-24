# ODF code-file indexing and retrieval check

## Scope

ODF 1.0.5 scanned only PDF, DOCX, and TXT. On this fixture it found **0 of
100** source files. The source-file update accepts readable text with any
extension or none, while skipping binary and hidden files. It also scans
ordinary project folders such as `scripts`, `include`, and `bin`. It reads
code as text; it never executes it. Source text is capped at 1,000,000
characters per file. PDF, DOCX, and TXT keep their 100,000-character cap.

The reproducible fixture contains 100 synthetic source files in 20 programming
languages, five per language, totaling 4.32 MB. Each has one task description
in a code comment and a function name, plus repetitive helper code. Twenty
task markers are beyond character 100,000. Queries use different words from
the file descriptions. The test also has 20 exact identifier lookups and 20
unrelated queries. All runs used the local, free BGE-small embedding model
and ODF's actual indexing and search methods.

## Measured results

| Method | Natural-language rank 1 / 100 | Top 10 / 100 | Unrelated queries returning files / 20 |
|---|---:|---:|---:|
| Full source chunks only | 20 | 22 | 0 |
| Full source plus condensed comment chunks | **70** | **86** | **0** |

The enhanced index found **20/20** targets placed past the old 100,000-character
limit in the top ten, compared with **2/20** using full-source chunks alone.
Exact identifier lookup rose from **17/20** to **20/20** at rank one. Every
source file and all 100 task markers were extracted; the enhanced index had
5,054 chunks, including 100 comment-summary chunks. Results for each query,
language, and target position are in the [visual report](visual-report.html)
and [query data](enhanced_results.json).

A separate fresh index of eight real ODF Python modules found the intended
module at rank one for **7/8** manually written queries and in the top three
for **8/8**. This is a small sanity check, reported separately from the
synthetic 100-file result. See [real-code results](real_repo_results.json).

The original 4,954 body chunks took **806.9 seconds** to index on this laptop.
Adding comment chunks to cached body vectors took **18.6 seconds**; a fresh
enhanced index was not timed separately. Median query times were 22.6 ms for
the body-only run and 33.4 ms for the enhanced run. These are sequential
local runs and do not establish a precise speed difference. Tokenization
audited all 4,954 body chunks: **60 (1.2%)** exceeded the embedding model's
512-token input budget and may be truncated.

## Interpretation and limits

The body-only result was poor despite complete extraction because thousands
of near-identical helper chunks crowded out the task-bearing passage. The
new index keeps those full source chunks and adds comment summaries as early
searchable chunks. That recovered many natural-language queries without
loosening ODF's relevance filter.

All 14 remaining missed targets had comment-summary cosine below ODF's 0.70
relevance cutoff. The highest best-summary cosine among the 20 unrelated
queries was 0.627. We kept the existing cutoff: tuning it on this synthetic
set could admit unrelated results in real projects. The
[score audit](summary_proxy.json) records the per-query values.

The misses cluster by query wording, not programming language. The query
"work out when entries time out" for code described as "calculate expiration
windows" reached the correct file in the top ten for **7/20** domains and
never at rank one. Three other operation paraphrases reached **20/20** in the
top ten. This is a semantic paraphrase weakness in the current BGE model and
guardrail, not a failure to read those language formats.

The files are synthetic and not intended to compile. Their repetition makes
candidate crowding unusually severe, while the English task comments make
comment-based search unusually favorable. The 100 query labels identify one
source file each and do not prove every other result is irrelevant. The
queries were written from known fixture tasks, so this is a coverage and
regression benchmark, not a general code-understanding score. Code with
little or no explanatory text may rely on exact identifiers and can still
produce weak semantic matches. Other spoken languages were not evaluated.

The 100-file ranking test covers 20 programming languages. Separate tests
verify unfamiliar extensions, extensionless scripts, UTF-16 source, binary
rejection, and file-change cleanup. Readable source text in further languages
should be indexed by the same content check; retrieval accuracy for each
language remains unmeasured.

## Comment-free source update (ODF 1.0.9 preview)

The first fixture favored explanatory comments, so it did not answer whether
ODF could find code when comments are absent. We removed comments from the same
100 synthetic files, kept their descriptive identifiers, and ran the full app
index and search on a separate state directory. The updated index adds phrases
split from source identifiers as searchable chunks. It also keeps all source
chunks and the existing rejection thresholds. The [visual comparison](no-comment-report.html)
and [query-level results](no_comment_enhanced_results.json) show the outcome.

| Comment-free source | Intended file rank 1 / 100 | Top 10 / 100 | Unrelated queries returning files / 20 |
|---|---:|---:|---:|
| Previous source chunks only | 1 | 1 | 0 |
| Source chunks plus identifier phrases | **72** | **90** | **0** |

The updated run found all 20 target identifiers placed after the old 100,000
character cutoff at rank one. The previous run found 10 at rank one and 20 in
the top three. The original source index took 846.9 seconds. Adding 100 identifier
chunks to the cached body index took 18.2 seconds; this is not a
measurement of fresh indexing speed. Median local query times were 27.1 ms
before and 20.3 ms after, with no controlled speed comparison.

The same change did **not** improve the eight-file real Python check after
comments and docstrings were removed: both versions found 7/8 targets at rank
one and in the top eight. One query about recognizing readable files with
unknown extensions still missed. Its behavior lives in branch logic more than
in the function name. Identifier phrases improve descriptive names; they do
not make the general English BGE model understand arbitrary uncommented code.
Files with opaque names, unusual syntax, or behavior only apparent from control
flow remain an open retrieval problem. The 100 synthetic files are repetitive
and labeled with one target each, so the large improvement cannot be treated
as a real-world accuracy estimate.

ODF 1.0.9 marks indexed source revisions and automatically refreshes older
source entries on the next index pass. It leaves document entries and user files
in place. A same-content refresh also removes outdated vector chunks. Explicit
filename queries now require an exact indexed filename, preventing a request
for a missing `.docx` from showing semantically similar but unrelated files.

## Reproduce

From the repository root, with the local ODF Python environment installed:

```bash
venv/bin/python evaluations/code100/generate.py
venv/bin/python evaluations/code100/audit_baseline.py
HF_HUB_OFFLINE=1 venv/bin/python evaluations/code100/evaluate.py
HF_HUB_OFFLINE=1 venv/bin/python evaluations/code100/summary_enhance.py
HF_HUB_OFFLINE=1 venv/bin/python evaluations/code100/real_repo_check.py
venv/bin/python evaluations/code100/render.py
```

The generated corpus and vector index stay under the ignored
`evaluations/code100/corpus` and `evaluations/code100/state` directories.
`summary_enhance.py` expects the baseline index and should run once on it;
regenerate a fresh state before repeating the full sequence. The installed
user index was not used in this evaluation.
