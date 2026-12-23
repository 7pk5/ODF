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


class FileIndexer:
    def __init__(self):
        """Initialize the file indexer."""
        self.workers = max(1, min(8, (os.cpu_count() or 2) - 1))
        self.supported_extensions = {'.pdf', '.docx', '.txt'}
        self.ignore_folders = {
            'node_modules', 'site-packages', 'dist-info', '__pycache__',
            'venv', 'env', 'odf_env', 'libs', 'include', 'scripts', 'bin', 'obj',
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
        for root, dirs, filenames in os.walk(folder_path, followlinks=True):
            # Filter directories in-place
            dirs[:] = [d for d in dirs if not self._should_skip_folder(os.path.join(root, d))]

            for file in filenames:
                _, ext = os.path.splitext(file.lower())
                if ext in self.supported_extensions:
                    full_path = os.path.join(root, file)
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
            return self._extract_txt_content(file_path)
        elif extension == '.pdf':
            return self._extract_pdf_content(file_path)
        elif extension == '.docx':
            return self._extract_docx_content(file_path)
        return ""

    def _extract_txt_content(self, file_path):
        encodings = ['utf-8', 'utf-16', 'latin-1', 'cp1252']
        for encoding in encodings:
            try:
                with open(file_path, 'r', encoding=encoding) as file:
                    return self._clean_text(file.read())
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

    def _clean_text(self, text):
        if not text:
            return ""
        # Remove excessive whitespace
        text = re.sub(r'[^\S\n]+', ' ', text)
        text = re.sub(r'\n{3,}', '\n\n', text)
        # Remove null bytes etc
        text = re.sub(r'[\x00-\x08\x0B\x0C\x0E-\x1F\x7F]', '', text)
        return text.strip()[:100000] # Cap text size to avoid huge tokens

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
