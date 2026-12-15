"""
Offline Document Finder (ODF) — entry point.

Press a hotkey, describe the file you remember, open it.
Everything stays on this laptop.

What happens when you run `python main.py`:
  1. Shortcut setup commands (--install-shortcut / --remove-shortcut) run and exit.
  2. Logging starts, so everything after this is recorded in odf.log.
  3. The system check runs (Windows: is the VC++ runtime installed?).
  4. The app starts: if ODF is already running, this copy just tells it to
     show/toggle and exits; otherwise it builds the window and waits for the user.
  5. If anything crashes, the safety net logs it and shows the user a message.

OS-specific code lives in platforms/ (windows.py / linux.py), not here.
"""

import logging
import sys

import platforms


# ── Logging ──────────────────────────────────────────────────────────────────

def _setup_logging() -> str:
    """Send all log messages to odf.log (and to the terminal when running from
    source). Returns the log file's path, to show in error messages."""
    log_path = platforms.log_path()

    # The packaged Windows .exe has no console window, so sys.stdout is None.
    # Libraries that print (e.g. model download progress) would then crash.
    # Point stdout/stderr at the log file instead, line by line ("buffering=1"),
    # so even the last lines before a crash are saved.
    if platforms.is_packaged() and sys.stdout is None:
        log_file = open(log_path, "a", encoding="utf-8", buffering=1)
        sys.stdout = log_file
        sys.stderr = log_file

    handlers = [logging.FileHandler(log_path, encoding="utf-8")]   # always: the file
    if not platforms.is_packaged():
        handlers.append(logging.StreamHandler(sys.stdout))          # developers: terminal too

    logging.basicConfig(
        level=logging.INFO,                                  # INFO, WARNING, ERROR (not DEBUG)
        format="%(asctime)s %(levelname)s %(message)s",      # "2026-12-14 12:00:47 INFO ..."
        handlers=handlers,
    )
    return log_path


# ── The app ──────────────────────────────────────────────────────────────────

def _app_icon():
    """The ODF logo for the window and taskbar."""
    import os
    from PySide6.QtGui import QIcon
    # Inside the .exe, PyInstaller unpacks bundled files into sys._MEIPASS
    base = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
    path = os.path.join(base, "ODF_Logo.ico")
    return QIcon(path) if os.path.exists(path) else QIcon()


def _run(argv) -> int:
    """Start ODF and return its exit code when the user quits."""
    from PySide6.QtWidgets import QApplication
    from ui.single_instance import InstanceServer, send_to_running

    # 1. The Qt application object must exist before any window (only one per program).
    app = QApplication(sys.argv)

    # 2. Is ODF already running? Then hand over the command and exit straight away.
    #    This is what makes Super+K (which runs `main.py --toggle`) work, and why
    #    a second launch never opens a second window.
    command = "toggle" if "--toggle" in argv else "show"
    if send_to_running(command):
        logging.info("ODF is already running; sent '%s'", command)
        return 0

    # 3. Only now load the heavy parts (UI, AI model, database). Doing it after
    #    step 2 keeps the hotkey's short-lived copy fast (~0.5 s).
    from ui import theme
    from ui.search_window import SearchWindow

    app.setApplicationName("ODF")
    app.setStyle("Fusion")                    # same look on Windows and Linux
    app.setFont(theme.font("body"))           # default font from the design system
    app.setWindowIcon(_app_icon())
    app.setQuitOnLastWindowClosed(False)      # hiding the window must NOT quit ODF

    # 4. Build the window (this also starts loading the model in the background).
    window = SearchWindow()

    # 5. Listen for later launches: "toggle" → show/hide, "show" → bring it back.
    server = InstanceServer(app)
    server.command.connect(
        lambda c: window.toggle() if c == "toggle" else window.show_window())

    # 6. Global hotkey. On Windows, Ctrl+K's callback runs on another thread, so we
    #    hand it a Qt signal (bridge.toggle.emit); Qt then toggles the window safely
    #    on the main thread. Show the key combination as a key cap in the search bar.
    label = platforms.register_hotkey(window.bridge.toggle.emit)
    window.set_hotkey_label(label)

    # 7. Show the window and run Qt's event loop: the program waits here, reacting
    #    to typing, clicks and the hotkey, until the user clicks Quit.
    window.show_window()
    code = app.exec()

    platforms.unregister_hotkey()
    return code


def main():
    argv = sys.argv[1:]

    # Shortcut setup is a one-off command: do it and exit without opening the app.
    if "--install-shortcut" in argv or "--remove-shortcut" in argv:
        sys.exit(platforms.shortcut_cli(argv))

    log_path = _setup_logging()          # first, so every later step is recorded
    logging.info("ODF starting")
    platforms.check_system()             # exits with a clear message if not ready

    # Safety net: whatever goes wrong inside the app, log it, tell the user where
    # the log is, and exit with code 1. ODF never disappears silently.
    try:
        sys.exit(_run(argv))
    except SystemExit:
        raise                            # a normal exit, not an error: let it through
    except Exception as exc:
        logging.exception("Fatal error") # full traceback → odf.log
        try:
            from PySide6.QtWidgets import QApplication, QMessageBox
            if QApplication.instance():  # Qt already started → use its popup
                QMessageBox.critical(None, "ODF stopped",
                                     f"ODF stopped unexpectedly.\n\n{exc}\n\nLog: {log_path}")
            else:                        # crashed before Qt → the OS's own popup
                platforms.show_startup_error("ODF stopped", f"{exc}\n\nLog: {log_path}")
        except Exception:
            pass                         # the popup itself failed; it's logged already
        sys.exit(1)


if __name__ == "__main__":
    main()
