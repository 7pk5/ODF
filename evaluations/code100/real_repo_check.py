"""Small, clearly separate sanity check on eight real ODF Python modules."""

import json
import os
import shutil
import sys
import ast
import io
import tokenize
from pathlib import Path

ROOT = Path(__file__).resolve().parent
PREVIEW = ROOT.parent / "research100" / "ui_preview"
sys.path.insert(0, str(PREVIEW))
os.environ.setdefault("HF_HUB_OFFLINE", "1")

from search_engine import FileIndexer, FileManifest, FolderRegistry, IncrementalIndexer, VectorSearch

SOURCES = {
    "file_indexer.py": ("search_engine/file_indexer.py", "Where does the app detect readable source files with unknown extensions?"),
    "file_manifest.py": ("search_engine/file_manifest.py", "Which module stores opening passages for keyword ranking?"),
    "vector_search.py": ("search_engine/vector_search.py", "Where does search combine vector similarity and full text evidence?"),
    "incremental_indexer.py": ("search_engine/incremental_indexer.py", "Which module publishes changed file chunks and removes old revisions?"),
    "file_watcher.py": ("search_engine/file_watcher.py", "Which module watches for filesystem changes?"),
    "embedder.py": ("search_engine/embedder.py", "Where is the local embedding model loaded?"),
    "search_window.py": ("ui/search_window.py", "Which module renders the floating search window?"),
    "build_linux.py": ("build_linux.py", "Which script packages the Linux application with PyInstaller?"),
}


def without_explanations(text):
    """Remove Python comments and docstrings without executing the source."""
    lines = text.splitlines(keepends=True)
    for token in reversed(list(tokenize.generate_tokens(io.StringIO(text).readline))):
        if token.type == tokenize.COMMENT:
            index, column = token.start[0] - 1, token.start[1]
            lines[index] = lines[index][:column] + "\n"
    tree = ast.parse(text)
    for node in ast.walk(tree):
        body = getattr(node, "body", None)
        if isinstance(body, list) and body and isinstance(body[0], ast.Expr) and isinstance(body[0].value, ast.Constant) and isinstance(body[0].value.value, str):
            for number in range(body[0].lineno - 1, body[0].end_lineno):
                lines[number] = "\n"
    return "".join(lines)


def main():
    state = ROOT / "state"
    mode = os.environ.get("ODF_REAL_MODE", "normal")
    corpus = state / ("real_corpus" if mode == "normal" else f"real_{mode}_corpus")
    corpus.mkdir(parents=True, exist_ok=True)
    for name, (source, _) in SOURCES.items():
        if mode == "normal":
            shutil.copy2(PREVIEW / source, corpus / name)
        else:
            (corpus / name).write_text(without_explanations((PREVIEW / source).read_text()))
    stem = "real" if mode == "normal" else f"real_{mode}"
    engine = VectorSearch(str(state / f"{stem}_vectors"))
    manifest = FileManifest(state / f"{stem}_files.db")
    registry = FolderRegistry(state / f"{stem}_folders.db")
    folder = next((row["id"] for row in registry.get_all() if row["path"] == str(corpus.resolve())), None)
    if folder is None:
        folder = registry.add_folder(str(corpus))
    file_indexer = FileIndexer()
    if mode != "normal":
        file_indexer.code_comment_summary = lambda _content: ""
    if mode == "no_comments_baseline":
        file_indexer.code_symbol_summary = lambda _content: ""
    report = IncrementalIndexer(engine, file_indexer, manifest, registry).index_folder(folder)
    if report.get("indexed_files") != len(SOURCES):
        raise RuntimeError(report)
    outcomes = []
    for name, (_, query) in SOURCES.items():
        result = [Path(hit["file_path"]).name for hit in engine.search(query, top_k=8, group_by_file=True)]
        outcomes.append({"query": query, "target": name, "rank": result.index(name) + 1 if name in result else None,
                         "results": result})
    summary = {"files": len(SOURCES), "chunks": engine.collection.count(),
               "rank1": sum(row["rank"] == 1 for row in outcomes),
               "top3": sum(row["rank"] is not None and row["rank"] <= 3 for row in outcomes),
               "top8": sum(row["rank"] is not None for row in outcomes)}
    output = "real_repo_results.json" if mode == "normal" else f"real_{mode}_results.json"
    (ROOT / output).write_text(json.dumps({"summary": summary, "queries": outcomes}, indent=2))
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
