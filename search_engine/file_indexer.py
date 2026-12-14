"""
File indexer.

Finds supported documents under a folder, skips files that are already
indexed and unchanged, and extracts their text on a thread pool.
"""

import hashlib
import logging
import os
import re
from concurrent.futures import ThreadPoolExecutor, as_completed

from docx import Document
from pdfminer.high_level import extract_text as extract_pdf_text

log = logging.getLogger(__name__)
logging.getLogger("pdfminer").setLevel(logging.ERROR)   # pdfminer is very chatty

SUPPORTED_EXTENSIONS = {".pdf", ".docx"}
MAX_CHARS = 100_000          # cap per document so one huge file can't dominate
MAX_WORKERS = 8

# Folders that never hold user documents
IGNORED_NAMES = {
    "node_modules", "site-packages", "dist-info", "__pycache__",
    "venv", "env", "odf_env", "libs", "include", "scripts", "bin", "obj",
}
WINDOWS_SYSTEM_PREFIXES = (
    "C:\\WINDOWS", "C:\\PROGRAM FILES", "C:\\PROGRAM FILES (X86)",
    "C:\\SYSTEM32", "C:\\PROGRAMDATA", "C:\\USERS\\DEFAULT", "C:\\BOOT", "C:\\RECOVERY",
)


def document_id(path: str, mtime: float) -> str:
    """Fingerprint of a file version: changes whenever the file is modified."""
    return hashlib.md5(f"{path}_{mtime}".encode()).hexdigest()


class FileIndexer:
    def __init__(self):
        self.supported_extensions = SUPPORTED_EXTENSIONS

    def scan_directory(self, folder_path):
        """Return every supported file under folder_path (recursive)."""
        if not os.path.exists(folder_path):
            raise ValueError(f"Folder does not exist: {folder_path}")

        found = []
        for root, dirs, files in os.walk(folder_path, followlinks=True):
            dirs[:] = [d for d in dirs if not self._should_skip_folder(os.path.join(root, d))]
            for name in files:
                if os.path.splitext(name.lower())[1] in self.supported_extensions:
                    found.append(os.path.join(root, name))
        log.info("Found %d supported files in %s", len(found), folder_path)
        return found

    def process_files(self, file_paths, existing_ids=None):
        """Yield {id, content, metadata} for each new or modified file.

        Files whose fingerprint is already in existing_ids are skipped before
        any text extraction, which is what keeps re-indexing cheap.
        """
        existing_ids = existing_ids or set()
        to_process = []
        for path in file_paths:
            try:
                if document_id(path, os.stat(path).st_mtime) not in existing_ids:
                    to_process.append(path)
            except OSError:
                continue
        log.info("Indexing %d new or modified files (%d unchanged)",
                 len(to_process), len(file_paths) - len(to_process))

        # Threads, not processes: extraction is partly I/O-bound, and process
        # pools are fragile inside a frozen Windows executable.
        workers = min(MAX_WORKERS, os.cpu_count() or 1)
        with ThreadPoolExecutor(max_workers=workers) as pool:
            futures = [pool.submit(self._process_file, p) for p in to_process]
            for future in as_completed(futures):
                result = future.result()
                if result:
                    yield result

    def _process_file(self, file_path):
        try:
            ext = os.path.splitext(file_path.lower())[1]
            content = self._extract_content(file_path, ext)
            if not content:
                log.warning("No text found in %s", file_path)
                return None
            stats = os.stat(file_path)
            return {
                "id": document_id(file_path, stats.st_mtime),
                "content": content,
                "metadata": {
                    "source": file_path,
                    "filename": os.path.basename(file_path),
                    "modified": stats.st_mtime,
                    "size": stats.st_size,
                    "type": ext,
                },
            }
        except Exception:
            log.exception("Could not process %s", file_path)
            return None

    def _extract_content(self, file_path, extension):
        try:
            if extension == ".pdf":
                return self._clean_text(extract_pdf_text(file_path))
            if extension == ".docx":
                doc = Document(file_path)
                parts = [p.text for p in doc.paragraphs]
                parts += [cell.text for table in doc.tables
                          for row in table.rows for cell in row.cells]
                return self._clean_text("\n".join(parts))
        except Exception as exc:
            log.warning("Could not read %s: %s", file_path, exc)
        return ""

    @staticmethod
    def _clean_text(text):
        if not text:
            return ""
        text = re.sub(r"\s+", " ", text)                                # collapse whitespace
        text = re.sub(r"[\x00-\x08\x0B\x0C\x0E-\x1F\x7F]", "", text)    # control chars
        return text.strip()[:MAX_CHARS]

    @staticmethod
    def _should_skip_folder(folder_path):
        """Skip hidden folders, dev/build folders and Windows system folders."""
        name = os.path.basename(folder_path)
        if not name:
            return False
        if name.startswith(".") or name.lower() in IGNORED_NAMES:
            return True
        return os.path.normpath(folder_path.upper()).startswith(WINDOWS_SYSTEM_PREFIXES)
