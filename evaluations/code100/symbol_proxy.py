"""Test query-independent identifier summaries on comment-free source files."""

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
from evaluate import NEGATIVES

CASES = json.loads((ROOT / "cases.json").read_text())


def main():
    texts = [FileIndexer.code_symbol_summary(
             (ROOT / "no_comment_corpus" / case["file"]).read_text()) for case in CASES]
    assert all(texts)
    model = Embedder()
    sources = model.embed_texts(texts)
    queries = model.embed_texts([case["query"] for case in CASES])
    scores = queries @ sources.T
    ranks = [int(np.where(np.argsort(-scores[i]) == i)[0][0]) + 1 for i in range(len(CASES))]
    negatives = model.embed_texts(NEGATIVES) @ sources.T
    result = {"method": "BGE-small over identifier words only, no comments",
              "rank1": sum(rank == 1 for rank in ranks),
              "top3": sum(rank <= 3 for rank in ranks),
              "top10": sum(rank <= 10 for rank in ranks),
              "target_cosine": [round(float(value), 4) for value in scores.diagonal()],
              "negative_best_cosine": [round(float(value), 4) for value in negatives.max(axis=1)],
              "summary_chars": [len(text) for text in texts]}
    (ROOT / "symbol_proxy.json").write_text(json.dumps(result, indent=2))
    print({key: value for key, value in result.items()
           if key not in ("target_cosine", "negative_best_cosine", "summary_chars")})


if __name__ == "__main__":
    main()
