"""Measure source-file coverage of the 1.0.5 rules without changing an index."""

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent
cases = json.loads((ROOT / "cases.json").read_text())
legacy_extensions = {".pdf", ".docx", ".txt"}
seen = [case for case in cases if Path(case["file"]).suffix.lower() in legacy_extensions]
tail = [case for case in cases if case["target_offset"] > 100_000]
result = {"files": len(cases), "legacy_scanned": len(seen),
          "legacy_code_extension_support": False,
          "targets_beyond_old_text_cap": len(tail),
          "languages": sorted({case["language"] for case in cases})}
(ROOT / "baseline.json").write_text(json.dumps(result, indent=2))
print(json.dumps(result, indent=2))
