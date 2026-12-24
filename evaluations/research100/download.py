"""Download a small, rate-limited, reproducible arXiv evaluation corpus."""
import hashlib
import json
from pathlib import Path
import re
import time
import xml.etree.ElementTree as ET

import requests

ROOT = Path(__file__).resolve().parent
FIELDS = [
    ("machine_learning", "cs.LG", 7),
    ("electrical_engineering", "eess.SP", 7),
    ("astronomy", "astro-ph.EP", 7),
    ("materials_science", "cond-mat.mtrl-sci", 7),
    ("fluid_dynamics", "physics.flu-dyn", 7),
    ("optics", "physics.optics", 7),
    ("medical_physics", "physics.med-ph", 7),
    ("neuroscience", "q-bio.NC", 7),
    ("ecology", "q-bio.PE", 7),
    ("chemistry", "physics.chem-ph", 7),
    ("statistics", "stat.AP", 6),
    ("economics", "econ.GN", 6),
    ("finance", "q-fin.PM", 6),
    ("geophysics", "physics.geo-ph", 6),
    ("molecular_biology", "q-bio.BM", 6),
]
ATOM = "{http://www.w3.org/2005/Atom}"
EXCLUDED = re.compile(r"cryptograph|cryptanal|post.quantum|\bRSA\b|discrete.logarithm|lattice.based|\bAES\b|\bSHA-?\d|\bECDH|\bML-KEM", re.I)


def save(rows):
    (ROOT / "manifest.json").write_text(json.dumps(rows, indent=2, ensure_ascii=False))


def download():
    (ROOT / "papers").mkdir(exist_ok=True)
    (ROOT / "metadata").mkdir(exist_ok=True)
    manifest = ROOT / "manifest.json"
    rows = json.loads(manifest.read_text()) if manifest.exists() else []
    seen = {row["arxiv_id"].split("v")[0] for row in rows}
    session = requests.Session()
    session.headers["User-Agent"] = "ODF-retrieval-evaluation/1.0 (small local research corpus)"
    for field, category, target in FIELDS:
        have = sum(row["field"] == field for row in rows)
        if have == target:
            continue
        cache = ROOT / "metadata" / f"{field}.xml"
        if not cache.exists():
            time.sleep(3.1)
            response = session.get("https://export.arxiv.org/api/query", params={
                "search_query": f"cat:{category}", "max_results": 30,
                "sortBy": "submittedDate", "sortOrder": "descending",
            }, timeout=60)
            response.raise_for_status()
            cache.write_text(response.text)
        feed = ET.fromstring(cache.read_text())
        for entry in feed.findall(ATOM + "entry"):
            if have >= target:
                break
            title = " ".join(entry.findtext(ATOM + "title", "").split())
            abstract = " ".join(entry.findtext(ATOM + "summary", "").split())
            paper_id = entry.findtext(ATOM + "id").rsplit("/abs/", 1)[-1]
            if paper_id.split("v")[0] in seen or EXCLUDED.search(title + " " + abstract):
                continue
            pdf_url = f"https://arxiv.org/pdf/{paper_id}"
            destination = ROOT / "papers" / field / f"{paper_id.replace('/', '_')}.pdf"
            destination.parent.mkdir(exist_ok=True)
            error = None
            for attempt in range(3):
                try:
                    if not destination.exists():
                        time.sleep(3.1 + 10 * attempt)
                        response = session.get(pdf_url, timeout=75)
                        response.raise_for_status()
                        if not response.content.startswith(b"%PDF"):
                            raise ValueError("Response is not a PDF")
                        destination.with_suffix(".part").write_bytes(response.content)
                        destination.with_suffix(".part").replace(destination)
                    break
                except (requests.RequestException, ValueError) as exc:
                    error = str(exc)
            if not destination.exists():
                print(f"SKIP {paper_id}: {error}", flush=True)
                continue
            row = dict(field=field, category=category, arxiv_id=paper_id, title=title,
                       abstract=abstract, authors=[author.findtext(ATOM+"name") for author in entry.findall(ATOM+"author")],
                       published=entry.findtext(ATOM+"published"),
                       url=f"https://arxiv.org/abs/{paper_id}", pdf_url=pdf_url,
                       path=str(destination.relative_to(ROOT)),
                       bytes=destination.stat().st_size,
                       sha256=hashlib.sha256(destination.read_bytes()).hexdigest())
            rows.append(row)
            seen.add(paper_id.split("v")[0])
            have += 1
            save(rows)
            print(f"DOWNLOADED {len(rows)}/100 {field} {paper_id} {title[:85]}", flush=True)
        if have != target:
            raise RuntimeError(f"{field}: wanted {target}, downloaded {have}")
    assert len(rows) == 100 and len({row["field"] for row in rows}) == 15
    print("COMPLETE 100 PDFs across 15 fields", flush=True)


if __name__ == "__main__":
    download()
