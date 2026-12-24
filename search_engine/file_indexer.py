"""
File Indexer
Scans folders and extracts content from PDF, DOCX, and TXT files using parallel processing.
"""

import os
import hashlib
from concurrent.futures import ThreadPoolExecutor, as_completed
from pdfminer.high_level import extract_text as extract_pdf_text
from docx import Document
import re
import logging

# Suppress annoying PDFMiner warnings
logging.getLogger("pdfminer").setLevel(logging.ERROR)

DOCUMENT_EXTENSIONS = {'.pdf', '.docx', '.txt'}
CODE_EXTENSIONS = {
    '.py', '.js', '.ts', '.go', '.rs', '.java', '.c', '.cpp', '.cs',
    '.rb', '.kt', '.swift', '.php', '.scala', '.sh', '.sql', '.r',
    '.lua', '.jl', '.dart',
}
SUPPORTED_EXTENSIONS = DOCUMENT_EXTENSIONS | CODE_EXTENSIONS
MAX_DOCUMENT_CHARS = 100_000
MAX_CODE_CHARS = 1_000_000


class FileIndexer:
    def __init__(self):
        """Initialize the file indexer."""
        self.workers = max(1, min(8, (os.cpu_count() or 2) - 1))
        self.supported_extensions = SUPPORTED_EXTENSIONS
        self.ignore_folders = {
            'node_modules', 'site-packages', 'dist-info', '__pycache__',
            'venv', 'env', 'odf_env', 'obj',
            '.git', '.hg', '.svn', '.idea', '.vscode', 'dist', 'build', 'target',
        }

    def scan_directory(self, folder_path):
        """
        Scans the folder and returns a list of supported files with mtimes.
        Returns dict: {file_path: mtime}
        """
        if not os.path.exists(folder_path):
            raise ValueError(f"Folder does not exist: {folder_path}")

        files = {}
        for root, dirs, filenames in os.walk(folder_path, followlinks=False):
            # Filter directories in-place
            dirs[:] = [d for d in dirs if not self._should_skip_folder(os.path.join(root, d))]

            for file in filenames:
                full_path = os.path.join(root, file)
                if os.path.islink(full_path) or not self.is_supported_file(full_path):
                    continue
                try:
                    mtime = os.path.getmtime(full_path)
                    files[full_path] = mtime
                except OSError:
                    pass

        print(f"Found {len(files)} supported files to scan.")
        return files

    def process_files(self, file_paths, existing_ids=None):
        """
        Process a list of files in parallel and yield documents.
        """
        if existing_ids is None:
            existing_ids = set()

        print(f"Processing {len(file_paths)} files with {len(existing_ids)} existing IDs...")

        files_to_process = []
        skipped_count = 0

        for f in file_paths:
            # Pre-calculate ID to check if we can skip
            try:
                file_stats = os.stat(f)
                doc_id = hashlib.md5(f"{f}_{file_stats.st_mtime}".encode()).hexdigest()

                if doc_id in existing_ids:
                    skipped_count += 1
                    continue

                files_to_process.append(f)
            except:
                continue

        print(f"Skipping {skipped_count} already indexed files. Processing {len(files_to_process)} new/modified files.")

        # Bound queued extraction results while embedding catches up.
        with ThreadPoolExecutor(max_workers=self.workers) as executor:
            window = 2 * self.workers
            for offset in range(0, len(files_to_process), window):
                paths = files_to_process[offset:offset + window]
                futures = [executor.submit(self._process_single_path_independent, path) for path in paths]
                for future in as_completed(futures):
                    result = future.result()
                    if result:
                        yield result

    def _process_single_path_independent(self, file_path):
        """
        Process a single file: extract text and metadata.
        """
        try:
            _, ext = os.path.splitext(file_path.lower())
            if not self.is_supported_file(file_path):
                return None

            before = os.stat(file_path)
            content = self._extract_content(file_path, ext)

            if not content or not content.strip():
                print(f"Warning: No text content found in {os.path.basename(file_path)}")
                return None

            file_stats = os.stat(file_path)
            if (before.st_mtime_ns, before.st_size) != (file_stats.st_mtime_ns, file_stats.st_size):
                return None
            doc_id = hashlib.md5(f"{file_path}_{file_stats.st_mtime}".encode()).hexdigest()
            return {
                "id": doc_id,
                "content": content,
                "metadata": {
                    "source": file_path,
                    "filename": os.path.basename(file_path),
                    "modified": file_stats.st_mtime,
                    "mtime_ns": file_stats.st_mtime_ns,
                    "size": file_stats.st_size,
                    "type": ext
                }
            }
        except Exception as e:
            print(f"Error processing {file_path}: {e}")
            return None

    def _extract_content(self, file_path, extension):
        """Extract text content from a file based on its extension."""
        if extension == '.txt':
            return self._extract_txt_content(file_path, MAX_DOCUMENT_CHARS)
        elif extension in CODE_EXTENSIONS:
            return self._extract_txt_content(file_path, MAX_CODE_CHARS)
        elif extension == '.pdf':
            return self._extract_pdf_content(file_path)
        elif extension == '.docx':
            return self._extract_docx_content(file_path)
        elif self.is_supported_file(file_path):
            return self._extract_txt_content(file_path, MAX_CODE_CHARS)
        return ""

    def is_supported_file(self, file_path, allow_missing=False):
        """Accept known documents and readable source text in any extension."""
        name = os.path.basename(file_path)
        if name.startswith('.'):
            return False
        extension = os.path.splitext(name.lower())[1]
        if extension in {'.pdf', '.docx'}:
            return True
        try:
            with open(file_path, 'rb') as source:
                sample = source.read(8192)
        except FileNotFoundError:
            return allow_missing
        except OSError:
            return False
        if not sample:
            return False
        if sample.startswith((b'PK\x03\x04', b'\x1f\x8b', b'\x89PNG', b'\xff\xd8', b'GIF8', b'\x7fELF')):
            return False
        if sample.startswith((b'\xff\xfe', b'\xfe\xff')):
            text = sample.decode('utf-16', errors='ignore')
        else:
            if b'\x00' in sample:
                return False
            try:
                text = sample.decode('utf-8')
            except UnicodeDecodeError:
                text = sample.decode('latin-1')
        return sum(not (char.isprintable() or char in '\n\r\t') for char in text) <= len(text) * 0.02

    def _extract_txt_content(self, file_path, max_chars=MAX_DOCUMENT_CHARS):
        encodings = ['utf-8', 'utf-16', 'latin-1', 'cp1252']
        for encoding in encodings:
            try:
                with open(file_path, 'r', encoding=encoding) as file:
                    return self._clean_text(file.read(max_chars * 2), max_chars)
            except:
                continue
        return ""

    def _extract_pdf_content(self, file_path):
        try:
            content = extract_pdf_text(file_path)
            return self._clean_text(content)
        except:
            return ""

    def _extract_docx_content(self, file_path):
        try:
            doc = Document(file_path)
            full_text = []
            for paragraph in doc.paragraphs:
                full_text.append(paragraph.text)
            for table in doc.tables:
                for row in table.rows:
                    for cell in row.cells:
                        full_text.append(cell.text)
            return self._clean_text('\n'.join(full_text))
        except:
            return ""

    def _clean_text(self, text, max_chars=MAX_DOCUMENT_CHARS):
        if not text:
            return ""
        # Remove excessive whitespace
        text = re.sub(r'[^\S\n]+', ' ', text)
        text = re.sub(r'\n{3,}', '\n\n', text)
        # Remove null bytes etc
        text = re.sub(r'[\x00-\x08\x0B\x0C\x0E-\x1F\x7F]', '', text)
        return text.strip()[:max_chars]

    @staticmethod
    def code_comment_summary(content):
        """Collect explanatory code comments for an additional search chunk.

        Normal source chunks remain indexed in full. The condensed comment text
        gives natural-language queries a way to find code buried deep in a file.
        """
        comments = []
        for line in content.splitlines():
            stripped = line.lstrip()
            if not stripped.startswith(("//", "--", "/*", "* ", "# ", "##", ";", "! ", "% ", "REM ")):
                continue
            comment = stripped.lstrip("/#-*;!% ").strip()
            if len(comment) >= 12 and any(char.isalpha() for char in comment):
                comments.append(comment)
        return "\n".join(dict.fromkeys(comments))

    @staticmethod
    def code_symbol_summary(content):
        """Turn descriptive code identifiers into searchable word phrases.

        This uses source text only. It works without comments or a parser for
        a particular programming language; ordinary source chunks remain too.
        """
        seen = set()
        phrases = []
        for line in content.splitlines():
            stripped = line.lstrip()
            if stripped.startswith(("//", "--", "/*", "* ", "# ", "##", ";", "! ", "% ", "REM ")):
                continue
            for name in re.findall(r"\b[A-Za-z_][A-Za-z_0-9]*\b", line):
                spaced = re.sub(r"([A-Z])([A-Z][a-z])", r"\1 \2", name)
                spaced = re.sub(r"([a-z])([A-Z])", r"\1 \2", spaced)
                parts = re.findall(r"[A-Za-z]+", spaced.replace("_", " "))
                if len(parts) < 2 or sum(len(part) for part in parts) < 8:
                    continue
                phrase = " ".join(part.lower() for part in parts)
                if phrase not in seen:
                    seen.add(phrase)
                    phrases.append(phrase)
        return "\n".join(phrases)

    def _should_skip_folder(self, folder_path):
        """Check if a folder should be skipped (hidden, dev envs)."""
        if not folder_path:
            return False

        name = os.path.basename(folder_path)

        # 1. Skip hidden directories
        if name.startswith('.'):
            return True

        # 2. Skip specific ignore patterns
        if name.lower() in self.ignore_folders:
            return True

        return False
