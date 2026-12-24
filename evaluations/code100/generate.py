"""Generate a deterministic, isolated 100-source-file retrieval fixture.

The files are synthetic examples, not compilable product code. Their purpose is
to exercise ODF's real extension scan, text extraction, chunking, and search.
"""

import hashlib
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent
CORPUS = ROOT / "corpus"

# Source description, distinct user phrasing. All five operations appear in
# each domain, so a query has to distinguish both subject and behavior.
DOMAINS = [
    ("rail reservation", "train bookings"),
    ("hospital triage", "emergency patient queue"),
    ("warehouse inventory", "stockroom items"),
    ("weather station", "climate sensor readings"),
    ("bank transfer", "money movements"),
    ("satellite telemetry", "spacecraft signals"),
    ("school enrollment", "student registration"),
    ("video streaming", "online playback"),
    ("farm irrigation", "crop watering"),
    ("air cargo", "flight freight"),
    ("power grid", "electric network"),
    ("library lending", "book loans"),
    ("wildlife tracking", "animal location records"),
    ("election ballot", "voting records"),
    ("restaurant ordering", "food purchases"),
    ("factory robotics", "assembly machine events"),
    ("marine navigation", "ship route data"),
    ("museum collection", "artifact catalog"),
    ("city parking", "vehicle spaces"),
    ("pharmacy dispensing", "medicine distribution"),
]
OPERATIONS = [
    ("deduplicate repeated events", "identify duplicate records"),
    ("calculate expiration windows", "work out when entries time out"),
    ("reconcile delayed updates", "merge late arriving changes"),
    ("validate permission rules", "check whether access is allowed"),
    ("summarize anomaly patterns", "report unusual behavior trends"),
]
# Twenty source-language extensions, five files each.
LANGUAGES = [
    ("Python", ".py", "#"), ("JavaScript", ".js", "//"),
    ("TypeScript", ".ts", "//"), ("Go", ".go", "//"),
    ("Rust", ".rs", "//"), ("Java", ".java", "//"),
    ("C", ".c", "//"), ("C++", ".cpp", "//"),
    ("C#", ".cs", "//"), ("Ruby", ".rb", "#"),
    ("Kotlin", ".kt", "//"), ("Swift", ".swift", "//"),
    ("PHP", ".php", "//"), ("Scala", ".scala", "//"),
    ("Bash", ".sh", "#"), ("SQL", ".sql", "--"),
    ("R", ".r", "#"), ("Lua", ".lua", "--"),
    ("Julia", ".jl", "#"), ("Dart", ".dart", "//"),
]


def identifier(text):
    return re.sub(r"[^a-z0-9]+", "_", text.lower()).strip("_")


def helper(language, n):
    name = f"helper_{n:04d}"
    if language == "Python": return f"def {name}(value):\n    return value + {n}\n\n"
    if language == "JavaScript": return f"function {name}(value) {{ return value + {n}; }}\n"
    if language == "TypeScript": return f"function {name}(value: number): number {{ return value + {n}; }}\n"
    if language == "Go": return f"func {name}(value int) int {{ return value + {n} }}\n"
    if language == "Rust": return f"fn {name}(value: i64) -> i64 {{ value + {n} }}\n"
    if language == "Java": return f"class Helper{n} {{ static int {name}(int value) {{ return value + {n}; }} }}\n"
    if language == "C": return f"int {name}(int value) {{ return value + {n}; }}\n"
    if language == "C++": return f"int {name}(int value) {{ return value + {n}; }}\n"
    if language == "C#": return f"class Helper{n} {{ public static int {name}(int value) {{ return value + {n}; }} }}\n"
    if language == "Ruby": return f"def {name}(value)\n  value + {n}\nend\n"
    if language == "Kotlin": return f"fun {name}(value: Int): Int = value + {n}\n"
    if language == "Swift": return f"func {name}(_ value: Int) -> Int {{ value + {n} }}\n"
    if language == "PHP": return f"function {name}($value) {{ return $value + {n}; }}\n"
    if language == "Scala": return f"object Helper{n} {{ def {name}(value: Int): Int = value + {n} }}\n"
    if language == "Bash": return f"{name}() {{ echo $(( $1 + {n} )); }}\n"
    if language == "SQL": return f"SELECT {n} AS {name};\n"
    if language == "R": return f"{name} <- function(value) value + {n}\n"
    if language == "Lua": return f"function {name}(value) return value + {n} end\n"
    if language == "Julia": return f"{name}(value) = value + {n}\n"
    if language == "Dart": return f"int {name}(int value) => value + {n};\n"
    raise ValueError(language)


def target(language, comment, function_name, domain, operation):
    # The function name and its surrounding comment form a realistic searchable
    # unit; the body is deliberately simple so this remains a retrieval test.
    intro = f"{comment} {operation} for {domain}. Process incoming records and produce a stable outcome.\n"
    body = helper(language, 9999).replace("helper_9999", function_name)
    return intro + body


def generate():
    CORPUS.mkdir(exist_ok=True)
    rows = []
    for domain_index, (domain, domain_alias) in enumerate(DOMAINS):
        language, extension, comment = LANGUAGES[domain_index]
        for operation_index, (operation, operation_alias) in enumerate(OPERATIONS):
            case = domain_index * 5 + operation_index + 1
            path = CORPUS / f"case_{case:03d}{extension}"
            fn = identifier(operation + " " + domain)
            tail = operation_index == 4
            # The fifth file for each language puts its only target after the
            # original 100k-character extraction cap.
            prefix = "<?php\n" if language == "PHP" else ("package fixture\n" if language == "Go" else "")
            pieces = [prefix]
            if tail:
                n = 0
                length = len(prefix)
                while length < 105_000:
                    part = helper(language, n)
                    pieces.append(part)
                    length += len(part)
                    n += 1
                pieces.append(target(language, comment, fn, domain, operation))
                pieces.extend(helper(language, i) for i in range(n, n + 200))
            else:
                marker = 20 if operation_index == 0 else 240
                for n in range(480):
                    if n == marker:
                        pieces.append(target(language, comment, fn, domain, operation))
                    pieces.append(helper(language, n))
            payload = "".join(pieces)
            offset = payload.index(f"{comment} {operation} for {domain}.")
            if tail:
                assert offset > 100_000, (path, offset)
            else:
                assert offset < 100_000, (path, offset)
            path.write_text(payload, encoding="utf-8")
            rows.append({"case": case, "language": language, "file": path.name,
                         "domain": domain, "operation": operation, "function": fn,
                         "target_offset": offset, "size": len(payload),
                         "zone": "after_100k" if tail else ("opening" if operation_index == 0 else "middle"),
                         "query": f"Which source handles {operation_alias} for {domain_alias}?",
                         "identifier_query": fn,
                         "sha256": hashlib.sha256(payload.encode()).hexdigest()})
    (ROOT / "cases.json").write_text(json.dumps(rows, indent=2))
    print(f"Created {len(rows)} files in {len(LANGUAGES)} languages; "
          f"{sum(r['size'] for r in rows) / 1e6:.1f} MB; "
          f"{sum(r['zone'] == 'after_100k' for r in rows)} targets after 100k")


if __name__ == "__main__":
    generate()
