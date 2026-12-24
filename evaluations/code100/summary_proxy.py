"""Probe whether comment summaries improve source-file candidate recall."""

import json
import os
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT.parent / "research100" / "ui_preview"))
os.environ.setdefault("HF_HUB_OFFLINE", "1")

from search_engine.embedder import Embedder
from search_engine.file_indexer import FileIndexer

cases = json.loads((ROOT / "cases.json").read_text())
texts = []
indexer = FileIndexer()
for case in cases:
    path = ROOT / "corpus" / case["file"]
    content = indexer._extract_content(str(path), path.suffix.lower())
    texts.append(indexer.code_comment_summary(content))
assert all(texts)
embedder = Embedder()
vectors = embedder.embed_texts(texts)
queries = embedder.embed_texts([case["query"] for case in cases])
scores = queries @ vectors.T
negative_queries = [row["query"] for row in json.loads((ROOT / "results.json").read_text())["queries"]
                    if row["kind"] == "negative"]
negative_scores = embedder.embed_texts(negative_queries) @ vectors.T
ranks = []
for i, score in enumerate(scores):
    ranked = np.argsort(-score)
    ranks.append(int(np.where(ranked == i)[0][0]) + 1)
summary = {"method": "BGE-small vectors of extracted code comments only",
           "files": len(cases), "rank1": sum(r == 1 for r in ranks),
           "top3": sum(r <= 3 for r in ranks), "top10": sum(r <= 10 for r in ranks),
           "ranks": ranks,
           "target_cosine": [round(float(score), 4) for score in scores.diagonal()],
           "negative_best_cosine": [round(float(score), 4) for score in negative_scores.max(axis=1)]}
enhanced_file = ROOT / "enhanced_results.json"
if enhanced_file.exists():
    enhanced = json.loads(enhanced_file.read_text())["queries"][:len(cases)]
    missing = [i for i, row in enumerate(enhanced) if cases[i]["file"] not in row["results"]]
    summary["enhanced_missing_targets"] = len(missing)
    summary["enhanced_missing_below_070"] = int(sum(scores[i, i] < .70 for i in missing))
(ROOT / "summary_proxy.json").write_text(json.dumps(summary, indent=2))
print({key: value for key, value in summary.items()
       if key not in ("ranks", "target_cosine", "negative_best_cosine")})
