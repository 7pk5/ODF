"""Freeze known-item labels before observing retrieval results."""
from collections import defaultdict
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent
papers = json.loads((ROOT / "manifest.json").read_text())
paraphrases = json.loads((ROOT / "paraphrases.json").read_text())
assert len(papers) == len(paraphrases) == 100
counts = defaultdict(int)
queries = []
for paper in papers:
    pid, field = paper["arxiv_id"], paper["field"]
    split = "development" if counts[field] < 3 else "test"
    counts[field] += 1
    for kind, query in [("title", paper["title"]), ("paraphrase", paraphrases[pid])]:
        queries.append(dict(id=f"{pid}_{kind}", field=field, target=pid, kind=kind,
                            split=split, query=query, label_basis="source paper title and author abstract"))

gibberish = [
    "helo", "asdfghjkl", "zzzxqvplmn", "qwertyuiop", "blorptastic quazzle",
    "zxqv 99713 plmnb", "flibberwump snazzle", "qzmxnvvb", "wubbalubba glorp",
    "xqplmz ttrrzz", "tralalax zorpnix", "zzkvvqq ppxm", "nonsensewordxyz",
    "blrrrp zzzzq", "qwertasdfzxcv",
]
outside = [
    "instructions for replacing the rubber seal on my washing machine",
    "renew my passport and book a consulate appointment",
    "a recipe for baking a chocolate birthday cake without eggs",
    "opening hours and ticket prices for the Louvre museum",
    "how to book a haircut at a nearby barber shop",
    "invoice for my home broadband subscription last month",
    "packing checklist for a weekend camping holiday",
    "instructions for programming the remote control of my garage door",
    "where can I buy a replacement bicycle inner tube",
    "hotel reservation confirmation for my honeymoon in Bali",
    "wedding invitation template with the ceremony address",
    "the warranty terms for my Samsung refrigerator",
    "how to change a string on an acoustic guitar",
    "my grocery shopping receipt from last Saturday",
    "the bus fare from Pune airport to my hotel",
]
for kind, items in [("gibberish", gibberish), ("outside_corpus", outside)]:
    for i, query in enumerate(items):
        # Alternate development/test within each negative family.
        split = "development" if (i + (kind == "outside_corpus")) % 2 == 0 else "test"
        queries.append(dict(id=f"{kind}_{i:02d}", field=kind, target=None, kind="negative",
                            negative_family=kind, split=split, query=query,
                            label_basis="synthetic string or everyday request outside the selected research topics"))
(ROOT / "queries.json").write_text(json.dumps(queries, indent=2, ensure_ascii=False))
print(len(queries), "queries frozen")
