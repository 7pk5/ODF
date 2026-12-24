"""Build reusable vectors from the release's extracted paper text."""
from concurrent.futures import ProcessPoolExecutor, as_completed
import hashlib
import json
import multiprocessing
from pathlib import Path
import sys
import time
import numpy as np

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "source"))
from search_engine.embedder import Embedder
from search_engine.vector_search import VectorSearch

MODEL = None


def encode(row):
    global MODEL
    output = ROOT / "embeddings" / (row["arxiv_id"] + ".npz")
    if output.exists():
        return dict(arxiv_id=row["arxiv_id"], reused=True)
    cache = ROOT / "text" / (row["arxiv_id"] + ".json")
    while not cache.exists():
        time.sleep(2)
    text = json.loads(cache.read_text())["content"]
    chunks = VectorSearch._recursive_text_split(None, text)
    if MODEL is None:
        MODEL = Embedder(cache_dir=str(ROOT.parents[1] / "models"))
    start = time.perf_counter()
    vectors = MODEL.embed_texts(chunks, batch_size=32)
    assert len(vectors) == len(chunks), row["arxiv_id"]
    staging = output.with_suffix(".npz.part")
    with staging.open("wb") as stream:
        np.savez(stream, vectors=vectors, content_sha256=hashlib.sha256(text.encode()).hexdigest())
    staging.replace(output)
    return dict(arxiv_id=row["arxiv_id"], chunks=len(chunks),
                embedding_s=time.perf_counter() - start, reused=False)


if __name__ == "__main__":
    (ROOT / "embeddings").mkdir(exist_ok=True)
    rows = json.loads((ROOT / "manifest.json").read_text())
    start = time.perf_counter()
    results = []
    with ProcessPoolExecutor(max_workers=3, mp_context=multiprocessing.get_context("spawn")) as pool:
        futures = [pool.submit(encode, row) for row in rows]
        for future in as_completed(futures):
            result = future.result()
            results.append(result)
            print("EMBEDDED", len(results), result, flush=True)
    (ROOT / "embedding.json").write_text(json.dumps(dict(
        workers=3, wall_s=time.perf_counter() - start, files=results,
        model="BAAI/bge-small-en-v1.5", batch_size=32,
        note="Offline parallel corpus preparation. Query runs use the frozen release retrieval code."), indent=2))
