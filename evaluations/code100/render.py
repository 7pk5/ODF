"""Create a standalone visual report from the measured code-search run."""

import html
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent
baseline = json.loads((ROOT / "results.json").read_text())
data = json.loads((ROOT / "enhanced_results.json").read_text())
real = json.loads((ROOT / "real_repo_results.json").read_text())
audit = json.loads((ROOT / "token_audit.json").read_text())
summary = data["summary"]
cases = json.loads((ROOT / "cases.json").read_text())
queries = data["queries"]

language_rows = []
for language in sorted({case["language"] for case in cases}):
    rows = [row for row in queries if row.get("kind") == "semantic" and row.get("language") == language]
    first = sum(row["results"][:1] == [row["target"]] for row in rows)
    ten = sum(row["target"] in row["results"] for row in rows)
    language_rows.append(f"<tr><th>{html.escape(language)}</th><td>{first}/5</td><td>{ten}/5</td></tr>")

zone_rows = []
for zone, label in (("opening", "Opening text"), ("middle", "Middle of file"),
                    ("after_100k", "Past old 100k cap")):
    item = summary["semantic_by_zone"][zone]
    zone_rows.append(f"<tr><th>{label}</th><td>{item['total']}</td><td>{item['top1']}</td>"
                     f"<td>{item['top10']}</td></tr>")

operation_rows = []
for operation in dict.fromkeys(case["operation"] for case in cases):
    matching = [(case, row) for case, row in zip(cases, queries[:len(cases)])
                if case["operation"] == operation]
    first = sum(row["results"][:1] == [case["file"]] for case, row in matching)
    ten = sum(case["file"] in row["results"] for case, row in matching)
    operation_rows.append(f"<tr><th>{html.escape(operation)}</th><td>{first}/20</td><td>{ten}/20</td></tr>")

assert len(queries) == len(baseline["queries"])
assert all(now["query"] == old["query"] for now, old in zip(queries, baseline["queries"]))
query_data = [{"language": row.get("language", ""), "kind": row["kind"],
               "zone": row.get("zone", ""), "query": row["query"],
               "target": row.get("target") or "", "top": row["results"][:3],
               "returned": len(row["results"]),
               "rank": row["results"].index(row["target"]) + 1
               if row["target"] in row["results"] else None,
               "old_rank": old["results"].index(old["target"]) + 1
               if old["target"] in old["results"] else None}
              for row, old in zip(queries, baseline["queries"])]
payload = json.dumps(query_data).replace("</", "<\\/")

page = """<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>ODF code search: 100 files</title><style>
:root{color-scheme:light dark;--bg:#f6f8fa;--panel:#fff;--ink:#1a2431;--muted:#536172;--border:#dae1e8;--accent:#2765aa;--good:#16805c}
@media(prefers-color-scheme:dark){:root{--bg:#101820;--panel:#1d2935;--ink:#ecf2f7;--muted:#b7c4d0;--border:#3c4a59;--accent:#8bbcf8;--good:#62d0a4}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);font:16px/1.5 system-ui,sans-serif}main{max-width:1060px;margin:auto;padding:32px 20px 70px}h1{font-size:clamp(2rem,5vw,3rem);line-height:1.13;margin:0 0 10px}h2{font-size:1.25rem;margin:0 0 12px}.eyebrow{color:var(--accent);font-size:.78rem;font-weight:800;letter-spacing:.09em;text-transform:uppercase}.intro,.note{color:var(--muted)}.intro{max-width:780px}.cards{display:grid;grid-template-columns:repeat(4,1fr);gap:11px;margin:25px 0}.card,.panel{background:var(--panel);border:1px solid var(--border);border-radius:12px;padding:19px}.card strong{display:block;font-size:1.8rem;line-height:1.2}.card span{color:var(--muted);font-size:.88rem}.panel{margin:18px 0}table{width:100%;border-collapse:collapse}th,td{text-align:left;padding:8px 10px;border-bottom:1px solid var(--border)}thead th{color:var(--muted);font-size:.84rem}.grid{display:grid;grid-template-columns:1fr 1fr;gap:16px}.scroll{max-height:380px;overflow:auto}.filters{display:flex;gap:10px;flex-wrap:wrap;margin:15px 0}input,select{background:var(--panel);border:1px solid var(--border);border-radius:7px;color:var(--ink);padding:8px;font:inherit}input{min-width:250px;flex:1}.query{border-top:1px solid var(--border);padding:10px 0}.query small{color:var(--muted)}.pass{color:var(--good);font-weight:700}.fail{color:#c6564d;font-weight:700}.note{font-size:.9rem}a{color:var(--accent)}@media(max-width:700px){.cards{grid-template-columns:repeat(2,1fr)}.grid{grid-template-columns:1fr}}
</style></head><body><main><div class="eyebrow">ODF · isolated local evaluation</div>
<h1>Code search across 100 large files</h1>
<p class="intro">Synthetic source files in 20 languages test ODF's real folder scan, extraction, indexing and search. Twenty task markers sit beyond the former 100,000-character text limit. This benchmark does not use your personal document index.</p>
<div class="cards"><div class="card"><strong>@@FILES@@</strong><span>Source files indexed</span></div><div class="card"><strong>@@EXTRACTED@@</strong><span>Task markers extracted</span></div><div class="card"><strong>@@RANKONE@@</strong><span>Natural-language queries at rank 1</span></div><div class="card"><strong>@@NEGATIVES@@</strong><span>Unrelated queries returning files</span></div></div>
<section class="panel"><h2>Before and after comment summaries</h2><table><thead><tr><th>Search method</th><th>Rank 1 / 100</th><th>Top 10 / 100</th><th>Unrelated returns / 20</th></tr></thead><tbody><tr><th>Full source chunks only</th><td>@@BASEONE@@</td><td>@@BASETEN@@</td><td>@@BASENEG@@</td></tr><tr><th>Full source + comment summaries</th><td>@@RANKONE@@</td><td>@@IMPROVEDTEN@@</td><td>@@NEGATIVES@@</td></tr></tbody></table></section>
<div class="grid"><section class="panel"><h2>Where the task appears</h2><table><thead><tr><th>Position</th><th>Queries</th><th>Rank 1</th><th>Top 10</th></tr></thead><tbody>@@ZONES@@</tbody></table></section><section class="panel"><h2>Run cost</h2><p><strong>@@CHUNKS@@</strong> indexed chunks from <strong>@@SIZE@@ MB</strong> of source. Baseline indexing took <strong>@@INDEXTIME@@ s</strong>; adding 100 comment vectors from cached body vectors took <strong>@@UPDATE@@ s</strong>. A fresh enhanced index was not timed separately.</p><p>Enhanced median query <strong>@@MEDIAN@@ ms</strong>; 95th percentile <strong>@@P95@@ ms</strong>.</p><p>Exact identifier lookups for the 20 tail files: <strong>@@IDENTIFIER@@</strong> at rank 1.</p></section></div>
<section class="panel"><h2>Real ODF modules</h2><p>An additional fresh index of eight real Python modules found the intended file first for <strong>@@REALONE@@/8</strong> manually written queries and in the top three for <strong>@@REALTHREE@@/8</strong>. This is a small sanity check, not a cross-language accuracy estimate.</p></section>
<section class="panel"><h2>By language</h2><div class="scroll"><table><thead><tr><th>Language</th><th>Rank 1</th><th>Top 10</th></tr></thead><tbody>@@LANGUAGES@@</tbody></table></div></section>
<section class="panel"><h2>By task wording</h2><p class="note">Each task was phrased differently in the query and source comment. Most misses concentrate in the expiration/timeout paraphrase.</p><table><thead><tr><th>Operation in source</th><th>Rank 1</th><th>Top 10</th></tr></thead><tbody>@@OPERATIONS@@</tbody></table></section>
<section class="panel"><h2>Explore query results</h2><div class="filters"><input id="filter" type="search" placeholder="Filter query or language" aria-label="Filter query or language"><select id="kind" aria-label="Query type"><option value="all">All query types</option><option value="semantic">Natural language</option><option value="identifier">Exact identifier</option><option value="negative">Unrelated</option></select></div><div id="queries" class="scroll" aria-live="polite"></div></section>
<section class="panel"><h2>Limits</h2><p>These are synthetic, repetitive files with task descriptions in code comments and function names. The results test indexing and retrieval behavior, not code understanding, compilation, or real-world accuracy. @@OVERBUDGET@@ of @@AUDITTOTAL@@ chunks exceeded the 512-token model budget.</p><p class="note">Unfamiliar text extensions and extensionless scripts are accepted by content sniffing; binaries and hidden files are skipped. Code extraction is capped at 1,000,000 characters per file. Search remains local and uses the free BGE-small embedding model.</p></section>
<p class="note">See <a href="REPORT.md">method and recommendations</a>, <a href="results.csv">query results CSV</a>, and <a href="cases.json">fixture manifest</a>.</p></main><script>
const data=@@QUERIES@@;const host=document.getElementById('queries'),filter=document.getElementById('filter'),kind=document.getElementById('kind');function render(){const text=filter.value.toLowerCase(),mode=kind.value;host.replaceChildren();for(const row of data){if(mode!=='all'&&row.kind!==mode)continue;if(text&&!((row.language+' '+row.query+' '+row.target).toLowerCase().includes(text)))continue;const box=document.createElement('div');box.className='query';const title=document.createElement('strong');title.textContent=row.query;box.append(title);const meta=document.createElement('div');const result=row.kind==='negative'?(row.returned?'Returned '+row.returned+' files':'No results'):('Rank '+(row.old_rank||'absent')+' → '+(row.rank||'absent'));meta.className=(row.kind==='negative'?!row.returned:!!row.rank)?'pass':'fail';meta.textContent=result;box.append(meta);const detail=document.createElement('small');detail.textContent=(row.language||row.kind)+' · '+row.zone+' · target: '+(row.target||'none')+' · top after: '+(row.top.join(', ')||'none');box.append(detail);host.append(box)}}filter.addEventListener('input',render);kind.addEventListener('change',render);render();
</script></body></html>"""
latencies = sorted(row["elapsed_ms"] for row in queries)
values = {"FILES": str(summary["files"]), "EXTRACTED": str(baseline["summary"]["all_targets_extracted"]),
          "RANKONE": f"{summary['semantic']['top1']}/100",
          "IMPROVEDTEN": str(summary["semantic"]["top10"]),
          "BASEONE": str(baseline["summary"]["semantic"]["top1"]),
          "BASETEN": str(baseline["summary"]["semantic"]["top10"]),
          "BASENEG": str(baseline["summary"]["negative"]["returned"]),
          "NEGATIVES": f"{summary['negative']['returned']}/{summary['negative']['total']}",
          "ZONES": "".join(zone_rows), "CHUNKS": str(summary["indexed_chunks"]),
          "SIZE": str(baseline["summary"]["total_source_mb"]),
          "INDEXTIME": str(baseline["summary"]["indexing_s"]),
          "UPDATE": str(summary["cached_vector_update_s"]),
          "MEDIAN": str(summary["median_query_ms"]),
          "P95": str(latencies[round((len(latencies) - 1) * .95)]),
          "IDENTIFIER": f"{summary['identifier']['top1']}/{summary['identifier']['total']}",
          "REALONE": str(real["summary"]["rank1"]), "REALTHREE": str(real["summary"]["top3"]),
          "OVERBUDGET": str(audit["over512"]), "AUDITTOTAL": str(audit["chunks"]),
          "LANGUAGES": "".join(language_rows), "OPERATIONS": "".join(operation_rows),
          "QUERIES": payload}
for key, value in values.items():
    page = page.replace("@@" + key + "@@", value)
(ROOT / "visual-report.html").write_text(page)
print(ROOT / "visual-report.html")
