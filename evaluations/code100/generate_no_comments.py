"""Create a 100-file source fixture with all explanatory comments removed."""

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent
CASES = json.loads((ROOT / "cases.json").read_text())
TARGET = ROOT / "no_comment_corpus"


def main():
    TARGET.mkdir(exist_ok=True)
    for case in CASES:
        source = ROOT / "corpus" / case["file"]
        target = TARGET / case["file"]
        marker = {"#": "#", "//": "//", "--": "--"}
        if case["language"] in ("Python", "Ruby", "Bash", "R", "Julia"):
            prefix = marker["#"]
        elif case["language"] in ("SQL", "Lua"):
            prefix = marker["--"]
        else:
            prefix = marker["//"]
        lines = [line for line in source.read_text().splitlines(keepends=True)
                 if not line.lstrip().startswith(prefix)]
        content = "".join(lines)
        assert case["function"] in content
        assert f"{case['operation']} for {case['domain']}" not in content
        target.write_text(content)
    print(f"Generated {len(CASES)} comment-free files in {TARGET}")


if __name__ == "__main__":
    main()
