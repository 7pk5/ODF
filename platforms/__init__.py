"""
Platform layer: the ONLY place in ODF that knows which operating system it runs on.

ODF supports two systems, and each has one file with everything that differs:

    platforms/windows.py   Windows: AppData folder, os.startfile, Ctrl+K hook,
                           VC++ runtime check, native error popup
    platforms/linux.py     Linux:   ~/.local/share folder, xdg-open, Super+K via
                           a GNOME custom shortcut

Both files offer the SAME function names. This file picks the right one when ODF
starts, so the rest of the app (search_engine/, ui/, main.py) simply writes

    from platforms import open_file, chroma_db_dir

and never has to ask "am I on Windows or Linux?".
"""

import os
import sys

# ── 1. Pick the module for this OS (done once, when ODF starts) ──────────────
# sys.platform is "win32" on every Windows (even 64-bit) and "linux" on Linux.
if sys.platform == "win32":
    from platforms import windows as _os
else:
    from platforms import linux as _os


# ── 2. Where ODF keeps its files ─────────────────────────────────────────────
# Two modes:
#   * Packaged app (the Windows .exe built by PyInstaller, "frozen"):
#     use the OS user-data folder, which is always writable without admin rights.
#   * Running from source (python main.py): use the project folder, so a
#     developer can see data/, models/ and odf.log right next to the code.

def is_packaged() -> bool:
    """True inside the PyInstaller-built executable."""
    return getattr(sys, "frozen", False)


def _project_root() -> str:
    # this file is ODF/platforms/__init__.py → two levels up is ODF/
    return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def app_data_dir() -> str:
    """Root folder for ODF's data: the OS user-data folder when packaged,
    the project folder when running from source."""
    return _os.user_data_dir() if is_packaged() else _project_root()


def _ensure(path: str) -> str:
    """Create the folder if it doesn't exist yet, then return it."""
    os.makedirs(path, exist_ok=True)
    return path


def log_path() -> str:
    """Full path of odf.log."""
    return os.path.join(_ensure(app_data_dir()), "odf.log")


def model_cache_dir() -> str:
    """Folder where the embedding model is downloaded once and cached."""
    return _ensure(os.path.join(app_data_dir(), "models"))


def chroma_db_dir() -> str:
    """Folder for the ChromaDB search index."""
    return _ensure(os.path.join(app_data_dir(), "data", "chroma_db"))


# ── 3. Everything else comes straight from the OS module ─────────────────────
# Same names on both systems; see windows.py / linux.py for what each one does.

open_file = _os.open_file              # open a document with its default app
open_folder = _os.open_folder          # open a folder in the file manager
check_system = _os.check_system        # startup check (Windows: VC++ runtime)
show_startup_error = _os.show_startup_error  # error popup before Qt is ready
register_hotkey = _os.register_hotkey  # set up the global show/hide shortcut
unregister_hotkey = _os.unregister_hotkey    # release it when ODF quits
shortcut_cli = _os.shortcut_cli        # --install-shortcut / --remove-shortcut
