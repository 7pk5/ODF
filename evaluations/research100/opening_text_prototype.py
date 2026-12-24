"""Test BM25 of ODF-extracted opening passages as a cheap reranking signal."""

import json
import re
import sqlite3
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent
rows = json.loads((ROOT / "advanced_comparison.json").read_text())["queries"]
source = sqlite3.connect(f'file:{ROOT / "files_parallel.db"}?mode=ro', uri=True)
chunks = defaultdict(dict)
for path, cid, body in source.execute(
        "SELECT p.path, p.chunk_id, l.body FROM passages p JOIN lexical l ON l.rowid=p.rowid"):
    index = int(cid.rsplit("_chunk_", 1)[1])
    if index < 8:
        chunks[Path(path).stem][index] = body
assert len(chunks) == 100

STOP = set("a an and are as at be by can do does for from how in is it of on or the to what when where which who with using via one".split())
depths = (1, 2, 4, 6, 8)
title_weights = (1, 3, 5)
rank_weights = (0.25, 0.5, 1, 2, 5)
lookup = {}
for depth in depths:
    db = sqlite3.connect(":memory:")
    db.execute("CREATE VIRTUAL TABLE docs USING fts5(paper_id UNINDEXED, lead, later)")
    db.executemany("INSERT INTO docs VALUES (?,?,?)", [
        (pid, parts.get(0, ""), " ".join(parts.get(i, "") for i in range(1, depth)))
        for pid, parts in chunks.items()
    ])
    for weight in title_weights:
        lookup[(depth, weight)] = {}
        for row in rows:
            tokens = [token for token in re.findall(r"[^\W_]+", row["query"].casefold())
                      if token not in STOP and len(token) > 1]
            if not tokens:
                found = []
            else:
                expression = " OR ".join(f'"{word}"' for word in dict.fromkeys(tokens[:20]))
                found = [result[0] for result in db.execute(
                    "SELECT paper_id FROM docs WHERE docs MATCH ? "
                    "ORDER BY bm25(docs, 0, ?, 1) LIMIT 10", (expression, weight))]
            lookup[(depth, weight)][row["id"]] = found
    db.close()


def reorder(row, lexical, weight):
    current = row["current"]
    def score(pid):
        value = 1 / (60 + current.index(pid) + 1)
        if pid in lexical:
            value += weight / (60 + lexical.index(pid) + 1)
        return value
    return sorted(current, key=lambda pid: (-score(pid), current.index(pid)))


def count(split, key, weight):
    positive = [row for row in rows if row["split"] == split and row["kind"] == "paraphrase"]
    positions = []
    for row in positive:
        ranked = reorder(row, lookup[key][row["id"]], weight)
        positions.append(ranked.index(row["target"]) + 1 if row["target"] in ranked else None)
    return {"top1": sum(value == 1 for value in positions),
            "top10": sum(value is not None for value in positions),
            "total": len(positive)}


choices = []
for key in lookup:
    for weight in rank_weights:
        development = count("development", key, weight)
        choices.append({"depth": key[0], "lead_weight": key[1],
                        "rank_weight": weight, "development": development,
                        "test": count("test", key, weight)})

# Select without consulting test metrics; ties favor less text and smaller weights.
chosen = max(choices, key=lambda row: (row["development"]["top1"],
                                        -row["depth"], -row["rank_weight"],
                                        -row["lead_weight"]))
data = {"method": "FTS5 BM25 on extracted opening PDF chunks, reranking only ODF-accepted files",
        "chosen": chosen, "choices": choices}
(ROOT / "opening_text_results.json").write_text(json.dumps(data, indent=2))
print(json.dumps(chosen, indent=2))
