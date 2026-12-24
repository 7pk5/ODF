"""Wait for corpus publication, then run and report the frozen-query evaluation."""
import json
import os
from pathlib import Path
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parent
while not (ROOT / "indexing.json").exists():
    time.sleep(5)
indexing = json.loads((ROOT / "indexing.json").read_text())
assert indexing["files"] == 100
env = dict(os.environ, HF_HUB_OFFLINE="1", ANONYMIZED_TELEMETRY="False",
           OPENBLAS_NUM_THREADS="1", TOKENIZERS_PARALLELISM="false")
with (ROOT / "evaluation.log").open("w") as stream:
    subprocess.run([sys.executable, str(ROOT / "evaluate.py"), "evaluate"],
                   stdout=stream, stderr=subprocess.STDOUT, env=env, check=True)
while not (ROOT / "embedding.json").exists():
    time.sleep(2)
subprocess.run([sys.executable, str(ROOT / "report.py")], check=True)
print("REPORT COMPLETE", flush=True)
