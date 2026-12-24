"""Cache production PDFMiner extraction in isolated worker processes."""
from concurrent.futures import ProcessPoolExecutor, as_completed
import json
import multiprocessing
from pathlib import Path
import sys
import time

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "source"))
from search_engine.file_indexer import FileIndexer


def extract(row):
    output = ROOT / "text" / (row["arxiv_id"] + ".json")
    if output.exists():
        return json.loads(output.read_text())
    start = time.perf_counter()
    path = ROOT / row["path"]
    content = FileIndexer()._extract_content(str(path), ".pdf")
    result = dict(arxiv_id=row["arxiv_id"], content=content,
                  characters=len(content), at_100k_cap=len(content) == 100000,
                  extraction_s=time.perf_counter() - start)
    staging = output.with_suffix(".json.part")
    staging.write_text(json.dumps(result, ensure_ascii=False))
    staging.replace(output)
    return result


if __name__ == "__main__":
    (ROOT / "text").mkdir(exist_ok=True)
    rows = json.loads((ROOT / "manifest.json").read_text())
    start = time.perf_counter()
    results = []
    with ProcessPoolExecutor(max_workers=4, mp_context=multiprocessing.get_context("spawn")) as executor:
        futures = {executor.submit(extract, row): row["arxiv_id"] for row in rows}
        for future in as_completed(futures):
            result = future.result()
            results.append({k: v for k, v in result.items() if k != "content"})
            print("EXTRACTED", len(results), result["arxiv_id"], result["characters"],
                  round(result["extraction_s"], 2), flush=True)
    (ROOT / "extraction.json").write_text(json.dumps(dict(
        workers=4, wall_s=time.perf_counter() - start, files=results,
        implementation="Frozen ODF FileIndexer._extract_content, unchanged PDFMiner and cleanup"), indent=2))
    assert len(results) == 100 and all(result["characters"] > 0 for result in results)
