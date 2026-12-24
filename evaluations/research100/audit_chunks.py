"""Measure the release character chunks against the cached encoder tokenizer."""
import json
from pathlib import Path
import statistics
import sys
from tokenizers import Tokenizer

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "source"))
from search_engine.vector_search import VectorSearch

path = next((ROOT.parents[1] / "models").rglob("tokenizer.json"))
tokenizer = Tokenizer.from_file(str(path))
tokenizer.no_truncation()
tokenizer.no_padding()
lengths = []
over_budget = []
for cache in sorted((ROOT / "text").glob("*.json")):
    data = json.loads(cache.read_text())
    chunks = VectorSearch._recursive_text_split(None, data["content"])
    encoded = tokenizer.encode_batch(chunks)
    for index, item in enumerate(encoded):
        count = len(item.ids)
        lengths.append(count)
        if count > 512:
            over_budget.append(dict(arxiv_id=data["arxiv_id"], chunk_index=index, tokens=count))
result = dict(chunks=len(lengths), mean_tokens=statistics.mean(lengths),
              median_tokens=statistics.median(lengths), max_tokens=max(lengths),
              above_512_tokens=len(over_budget),
              above_512_fraction=len(over_budget)/len(lengths),
              examples=sorted(over_budget,key=lambda x:x["tokens"],reverse=True)[:20])
(ROOT / "chunk_audit.json").write_text(json.dumps(result,indent=2))
print({k:v for k,v in result.items() if k!='examples'})
