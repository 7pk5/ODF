"""Write a readable report from saved measurements."""
from collections import Counter
import json
import math
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def percent(value):
    return "—" if value is None else f"{100 * value:.1f}%"


def interval(rate, n):
    if rate is None or not n:
        return "—"
    z = 1.96
    center = (rate + z*z/(2*n))/(1 + z*z/n)
    radius = z * math.sqrt(rate*(1-rate)/n + z*z/(4*n*n))/(1 + z*z/n)
    return f"{100*(center-radius):.1f}%–{100*(center+radius):.1f}%"


def write():
    summary = json.loads((ROOT / "summary.json").read_text())
    indexing = json.loads((ROOT / "indexing.json").read_text())
    extraction = json.loads((ROOT / "extraction.json").read_text())
    embedding = json.loads((ROOT / "embedding.json").read_text())
    audit = json.loads((ROOT / "chunk_audit.json").read_text())
    papers = json.loads((ROOT / "manifest.json").read_text())
    results = json.loads((ROOT / "query_results.json").read_text())
    counts = Counter(p["field"] for p in papers)
    selected = summary["selected_cutoff"]
    variants = summary["variants"]
    displayed = ["release_hybrid", "word_match", selected, "query_instruction"]
    names = {"release_hybrid": "Published hybrid", "word_match": "All query words",
             "query_instruction": "BGE query instruction", selected: f"Hybrid + selected raw cutoff {selected.rsplit('_', 1)[1]}"}
    base = variants["release_hybrid"]["by_kind_test"]
    tuned = variants[selected]["by_kind_test"]
    word = variants["word_match"]["by_kind_test"]
    n = base["paraphrase"]["positive_queries"]
    neg_n = base["negative"]["negative_queries"]
    first = round(n * base["paraphrase"]["hit1"])
    top5 = round(n * base["paraphrase"]["hit5"])
    tuned_hits = round(n * tuned["paraphrase"]["hit10"])
    tuned_neg = round(neg_n * tuned["negative"]["negative_return_rate"])
    strict_hits = round(n * word["paraphrase"]["hit10"])
    strong = variants["hybrid_cutoff_0.80"]["by_kind_test"]
    strong_lost = n - round(n * strong["paraphrase"]["hit10"])
    strong_neg = round(neg_n * strong["negative"]["negative_return_rate"])
    weak_neg = round(neg_n * variants["hybrid_cutoff_0.62"]["by_kind_test"]["negative"]["negative_return_rate"])
    instruction_first = round(n * variants["query_instruction"]["by_kind_test"]["paraphrase"]["hit1"])
    lines = ["# ODF evaluation on 100 research papers", "",
             "## Corpus and protocol", "",
             f"Downloaded and verified 100 unique arXiv PDFs across 15 subject categories, totaling {sum(p['bytes'] for p in papers)/1024**2:.1f} MiB.",
             f"The frozen baseline is commit `{summary['source_commit']}`. The model is `BAAI/bge-small-en-v1.5`.",
             "Each category contributes six or seven papers. Selection uses recent category results and removes cross-listed duplicates.",
             "",
             "The 230 frozen queries contain 100 title lookups, 100 abstract-informed paraphrases, 15 gibberish strings and 15 everyday requests outside the selected topics.",
             "Development uses 45 source papers and 15 negative queries. Test uses 55 different source papers and 15 negative queries.",
             "All 100 papers remain searchable in both stages. The split separates tuning queries and their source-paper labels.",
             "",
             "## Findings", "",
             f"BGE placed the intended paper first for {first} of {n} held-out paraphrases and within the top five for {top5} of {n}. The published pipeline returned files for {round(neg_n * base['negative']['negative_return_rate'])} of {neg_n} held-out negative queries.",
             f"The temporary all-query-word rule recovered {strict_hits} of {n} source papers. This rule is too restrictive as the default for semantic search on these queries.",
             f"A raw cosine cutoff of {selected.rsplit('_',1)[1]}, selected on development queries, recovered {tuned_hits} of {n} source papers and returned files for {tuned_neg} of {neg_n} negative queries. The per-query results identify the remaining false acceptances.",
             f"At 0.80, {strong_neg} of {neg_n} negative test queries returned results, while {strong_lost} of {n} valid source papers were lost. This is a measurable rejection-versus-recovery tradeoff.",
             f"The earlier provisional 0.62 cutoff returned files for {weak_neg} of {neg_n} held-out negative queries. The family table separates gibberish from everyday requests.",
             f"The BGE query instruction placed {instruction_first} of {n} source papers at rank 1, compared with {first} for the baseline. A small difference on this sample does not establish a general improvement.",
             "These outcomes show useful source-paper ranking alongside weak rejection in the published system. They do not justify replacing the encoder with an SSM.",
             "",
             "## Held-out retrieval results", "",
             "A hit means the known source paper appeared in the result list. Other returned papers may also be relevant.",
             "The table below reports the 55 held-out paraphrases. Negative return rate uses the 15 held-out negative queries. Lower is better for that column.",
             "",
             "| Configuration | Source paper at rank 1 | Source paper in top 10 | MRR@10 | Negative queries returning files |",
             "|---|---:|---:|---:|---:|"]
    for name in displayed:
        para = variants[name]["by_kind_test"]["paraphrase"]
        negative = variants[name]["by_kind_test"]["negative"]
        lines.append(f"| {names[name]} | {percent(para['hit1'])} | {percent(para['hit10'])} | {para['mrr10']:.3f} | {percent(negative['negative_return_rate'])} |")
    lines += ["", "The selected cutoff maximizes the average of development paraphrase Hit@10 and development negative rejection. Test outcomes do not choose the cutoff. Ties favor the lower cutoff in the predefined ascending list.",
              "", "| Configuration | Held-out title Hit@10 | Paraphrase Hit@10 95% Wilson interval | p95 query latency |",
              "|---|---:|---:|---:|"]
    for name in displayed:
        title = variants[name]["by_kind_test"]["title"]
        para = variants[name]["by_kind_test"]["paraphrase"]
        lines.append(f"| {names[name]} | {percent(title['hit10'])} | {interval(para['hit10'],para['positive_queries'])} | {variants[name]['test']['p95_ms']:.1f} ms |")
    lines += ["", "Latency is measured in one sequential traversal of the fixed query order. It includes query embedding and retrieval. Cutoff filtering reuses the baseline search and has the baseline latency estimate.",
              "", "## Test results by field", "",
              "Each field has only three or four held-out paraphrases, so per-field rates have substantial uncertainty.",
              "", "| Field | Downloaded papers | Test paraphrases | Published Hit@10 | Selected-cutoff Hit@10 | Word-match Hit@10 |",
              "|---|---:|---:|---:|---:|---:|"]
    for field in sorted(counts):
        base = variants["release_hybrid"]["paraphrase_by_field_test"][field]
        tuned = variants[selected]["paraphrase_by_field_test"][field]
        word = variants["word_match"]["paraphrase_by_field_test"][field]
        lines.append(f"| {field.replace('_',' ')} | {counts[field]} | {base['positive_queries']} | {percent(base['hit10'])} | {percent(tuned['hit10'])} | {percent(word['hit10'])} |")
    lines += ["", "## Rejection tradeoff", "",
              "| Raw cosine cutoff | Development paraphrase Hit@10 | Development negative return rate | Test paraphrase Hit@10 | Test negative return rate |",
              "|---|---:|---:|---:|---:|"]
    for name in sorted(n for n in variants if n.startswith("hybrid_cutoff")):
        dev = variants[name]["development"]
        devpara = variants[name]["development_paraphrases"]
        test = variants[name]["by_kind_test"]
        lines.append(f"| {name.rsplit('_',1)[1]} | {percent(devpara['hit10'])} | {percent(dev['negative_return_rate'])} | {percent(test['paraphrase']['hit10'])} | {percent(test['negative']['negative_return_rate'])} |")
    lines += ["", "## Negative query families", "",
              "| Configuration | Gibberish return rate | Out-of-scope request return rate |",
              "|---|---:|---:|"]
    for name in displayed:
        neg = variants[name]["negative_families_test"]
        lines.append(f"| {names[name]} | {percent(neg['gibberish']['negative_return_rate'])} | {percent(neg['outside_corpus']['negative_return_rate'])} |")
    capped = sum(item["at_100k_cap"] for item in extraction["files"])
    lines += ["", "## Ingestion and resources", "",
              f"- Successfully extracted and indexed {indexing['files']} PDFs into {indexing['chunks']:,} passages.",
              f"- {capped} of 100 papers reached the application's 100,000-character extraction cap.",
              f"- The source code uses approximately 1,000-character chunks with 100-character overlap.",
              f"- {audit['above_512_tokens']} of {audit['chunks']:,} chunks ({100*audit['above_512_fraction']:.2f}%) exceed 512 tokens before truncation. Mean length is {audit['mean_tokens']:.1f} tokens and the maximum is {audit['max_tokens']}.",
              f"- The resumed four-process extraction run took {extraction['wall_s']:.1f} seconds and reused previously completed caches.",
              f"- Three-process offline corpus embedding took {embedding['wall_s']:.1f} seconds.",
              f"- Publishing cached text and vectors took {indexing['publication_s']:.1f} seconds.",
              f"- Query-process peak RSS was {summary['peak_rss_mib']:.1f} MiB.",
              f"- Machine reported {indexing['cpus']} logical CPUs and platform `{indexing['platform']}`.",
              "",
              "These are separate offline stages. They do not establish end-to-end throughput or combined memory use for the desktop application's default threaded indexer. Initial interrupted indexing attempts are excluded from the completed run.",
              "",
              "## Examples from the test set", ""]
    examples = []
    for kind in ["paraphrase", "negative"]:
        candidates = [r for r in results if r["variant"] == "release_hybrid" and r["split"] == "test" and r["kind"] == kind]
        if kind == "paraphrase":
            candidates.sort(key=lambda r: (r["rank"] is not None, -(r["rank"] or 11)))
        examples += candidates[:3]
    paper_titles = {p["arxiv_id"]: p["title"] for p in papers}
    for row in examples:
        lines += [f"**Query** — {row['query']}", ""]
        if row["target"]:
            lines += [f"Known source — {paper_titles[row['target']]}. Published rank — {row['rank'] or 'outside top 10'}.", ""]
        else:
            first = row["hits"][0] if row["hits"] else None
            lines += [f"Published result — {paper_titles[first['arxiv_id']] if first else 'no results'}.", ""]
    lines += ["## Interpretation limits", "",
              "- This is known-item retrieval with one source-paper label per positive query. It does not measure exhaustive result precision or prove that every other returned file is irrelevant.",
              "- Queries and labels were authored by the evaluation assistant from author abstracts and titles. The labels have not received independent human relevance judgments.",
              "- Nonsense and ordinary requests test rejection on this corpus. They do not establish perfect rejection for every possible query.",
              "- Title queries are an easy control and must be interpreted separately from paraphrases.",
              "- Most positive queries are detailed paraphrases. Short ambiguous queries and misspellings need separate evaluation.",
              "- The corpus is an English arXiv convenience sample. It does not measure OCR, multilingual queries or all scientific fields.",
              "- Score thresholds are corpus-specific. A stronger threshold can remove genuinely relevant papers.",
              "- The word-match comparator requires all query tokens within the filename plus one passage. This is stricter than ordinary BM25 and can reject valid paraphrases.",
              "- Query instruction is the only encoder-input variation tested. This run does not compare BGE with an SSM or another embedding checkpoint.",
              "- Parallel corpus preparation uses the same encoder, source text and chunker. Its batching can differ at document boundaries from the desktop pipeline.",
              "",
              "## Evidence files", "",
              "See [paper sources](papers.csv), [queries and labels](queries.json), [per-query results](results.csv), [rankings and raw scores](query_results.json), [aggregate results](summary.json), and [reproduction instructions](README.md).",
              "",
              "Source access uses the [arXiv API](https://info.arxiv.org/help/api/user-manual.html). The exact PDF URLs and versions are preserved in [manifest.json](manifest.json).",
              ""]
    (ROOT / "REPORT.md").write_text("\n".join(lines))
    print(ROOT / "REPORT.md")


if __name__ == "__main__":
    write()
