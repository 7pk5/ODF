"""Open a file or folder with the operating system's default application."""

import logging
import os
import platform
import subprocess

log = logging.getLogger(__name__)


def _open(path: str) -> bool:
    if not os.path.exists(path):
        log.warning("Not found: %s", path)
        return False
    try:
        system = platform.system()
        if system == "Windows":
            os.startfile(path)                      # noqa: S606 (Windows only)
        elif system == "Darwin":
            subprocess.Popen(["open", path])
        else:
            subprocess.Popen(["xdg-open", path])
        return True
    except Exception:
        log.exception("Could not open %s", path)
        return False


def open_file(file_path: str) -> bool:
    """Open a document in its default app."""
    return _open(file_path)


def open_folder(folder_path: str) -> bool:
    """Open a folder in the file manager."""
    return _open(folder_path)
