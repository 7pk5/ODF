"""
Everything ODF does differently on WINDOWS.

Imported automatically by platforms/__init__.py when ODF runs on Windows.
platforms/linux.py offers the same function names for Linux.
"""

import logging
import os
import sys

log = logging.getLogger(__name__)

HOTKEY = "ctrl+k"          # the global shortcut on Windows
HOTKEY_LABEL = "Ctrl K"    # how it is shown in the search bar's key cap


# ── Where ODF keeps its files (packaged .exe only) ───────────────────────────

def user_data_dir() -> str:
    """C:\\Users\\<you>\\AppData\\Roaming\\ODF — writable without admin rights.
    (A program installed under Program Files may not write next to itself.)"""
    base = os.environ.get("APPDATA", os.path.expanduser("~"))
    return os.path.join(base, "ODF")


# ── Opening files ────────────────────────────────────────────────────────────

def open_file(path: str) -> bool:
    """Open a document with its default app (e.g. a PDF viewer).
    os.startfile is the same as double-clicking the file in Explorer."""
    if not os.path.exists(path):
        log.warning("Not found: %s", path)
        return False
    try:
        os.startfile(path)
        return True
    except OSError:
        log.exception("Could not open %s", path)
        return False


def open_folder(path: str) -> bool:
    """Open a folder in File Explorer (startfile on a folder does exactly that)."""
    return open_file(path)


# ── Startup check: the VC++ runtime ──────────────────────────────────────────
# Why: ODF's AI engine (ONNX Runtime) is written in C++. On Windows, C++ programs
# need two shared Microsoft files, msvcp140.dll and vcruntime140.dll (the
# "Visual C++ Redistributable"). Most PCs have them; a fresh Windows may not.
# Without them the engine cannot load, and Python would only show a cryptic
# "DLL load failed" error. So we check first and tell the user exactly what to
# install. We do NOT install it ourselves: that needs admin rights and the
# user's consent.

VCREDIST_URL = "https://aka.ms/vs/17/release/vc_redist.x64.exe"


def check_system() -> None:
    """Exit with a clear message if the VC++ runtime is missing."""
    import ctypes.util
    # find_library returns the file's path, or None if Windows can't find it
    missing = [dll for dll in ("msvcp140.dll", "vcruntime140.dll")
               if not ctypes.util.find_library(dll)]
    if missing:
        show_startup_error(
            "ODF needs a Windows component",
            "ODF needs the Microsoft Visual C++ Redistributable (2019 or later).\n\n"
            f"Install it from {VCREDIST_URL}, then start ODF again.",
        )
        sys.exit(1)   # exit code 1 = "stopped because of a problem"


def show_startup_error(title: str, text: str) -> None:
    """Windows' own message box. Used when ODF fails before Qt (the UI toolkit)
    has started, so Qt's QMessageBox isn't available yet."""
    log.error("%s: %s", title, text)
    import ctypes
    MB_ICONERROR = 0x10
    ctypes.windll.user32.MessageBoxW(None, text, title, MB_ICONERROR)


# ── Global hotkey: Ctrl+K ────────────────────────────────────────────────────
# Windows lets an app listen for a key combination anywhere, so ODF hooks
# Ctrl+K itself with the `keyboard` library.

def register_hotkey(on_toggle) -> str:
    """Call on_toggle() whenever Ctrl+K is pressed, from any app.

    Note: the keyboard library calls on_toggle on its OWN thread. Qt windows may
    only be changed from the main thread, so the caller passes a Qt signal's
    emit() here; Qt then runs the actual toggle safely on the main thread.

    Returns the text for the search bar's key cap, or "" if it failed.
    """
    try:
        import keyboard
        keyboard.add_hotkey(HOTKEY, on_toggle)
        log.info("Global hotkey %s registered", HOTKEY_LABEL)
        return HOTKEY_LABEL
    except Exception as exc:   # e.g. blocked by security software
        log.warning("Could not register %s: %s", HOTKEY_LABEL, exc)
        return ""


def unregister_hotkey() -> None:
    """Release the Ctrl+K hook when ODF quits."""
    try:
        import keyboard
        keyboard.unhook_all()
    except Exception:
        pass


def shortcut_cli(argv) -> int:
    """`main.py --install-shortcut` is a Linux feature; Ctrl+K needs no setup here."""
    print("On Windows, Ctrl+K works out of the box. Nothing to install.")
    return 0
