"""
Offline Document Finder (ODF)
Press a hotkey, describe the file you remember, open it. Everything stays on this laptop.
"""

import logging
import os
import sys

from utils.platform_paths import log_path as _log_path


def _setup_logging():
    """Write logs to the ODF data dir (EXE) or the project root (script mode)."""
    log_path = _log_path()

    # In windowed EXE mode sys.stdout/stderr are None.
    # Redirect both to the log file so tqdm/fastembed/chromadb don't crash
    # when they try to print download progress or status messages.
    if getattr(sys, 'frozen', False) and sys.stdout is None:
        _f = open(log_path, 'a', encoding='utf-8', buffering=1)
        sys.stdout = _f
        sys.stderr = _f

    handlers = [logging.FileHandler(log_path, encoding='utf-8')]
    if not getattr(sys, 'frozen', False):
        handlers.append(logging.StreamHandler(sys.stdout))

    logging.basicConfig(
        level=logging.INFO,
        format='%(asctime)s %(levelname)s %(message)s',
        handlers=handlers,
    )
    return log_path


def _native_error(title, text):
    """Show an error before Qt is available (Windows only; logs elsewhere)."""
    logging.error("%s: %s", title, text)
    if sys.platform == "win32":
        import ctypes
        ctypes.windll.user32.MessageBoxW(None, text, title, 0x10)


def _check_vcredist():
    """On Windows, ONNX Runtime needs VCREDIST 2019+. Warn early if DLLs are missing."""
    if sys.platform != "win32":
        return
    import ctypes.util
    missing = [dll for dll in ("msvcp140.dll", "vcruntime140.dll")
               if not ctypes.util.find_library(dll)]
    if missing:
        _native_error(
            "ODF needs a Windows component",
            "ODF needs the Microsoft Visual C++ Redistributable (2019 or later).\n\n"
            "Install it from https://aka.ms/vs/17/release/vc_redist.x64.exe, "
            "then start ODF again.",
        )
        sys.exit(1)


def _register_hotkey(window) -> str:
    """Set up the global hotkey. Returns the key-cap label, or "" if none.

    Windows/macOS: the `keyboard` library hooks Ctrl+K. Its callback runs on
    its own thread, so it only emits a Qt signal; the window toggles on the
    main thread.
    Linux: apps can't grab global keys (Wayland forbids it; `keyboard` needs
    root), so a GNOME shortcut runs `main.py --toggle` instead — see
    utils/linux_shortcut.py. Here we only read which keys it is bound to.
    """
    if sys.platform.startswith("linux"):
        from utils import linux_shortcut
        binding = linux_shortcut.current_binding()
        if binding:
            logging.info("GNOME shortcut %s runs ODF --toggle", binding)
            return linux_shortcut.key_cap(binding)
        logging.info("No global shortcut; run `main.py --install-shortcut` to add one")
        return ""
    try:
        import keyboard
        keyboard.add_hotkey('ctrl+k', window.bridge.toggle.emit)
        logging.info("Global hotkey Ctrl+K registered")
        return "Ctrl K"
    except Exception as e:  # Linux needs root; Wayland blocks global hooks
        logging.warning("Could not bind hotkey: %s", e)
        return ""


def _app_icon():
    from PySide6.QtGui import QIcon
    base = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
    path = os.path.join(base, "ODF_Logo.ico")
    return QIcon(path) if os.path.exists(path) else QIcon()


def _run(argv):
    from PySide6.QtWidgets import QApplication
    from utils.single_instance import InstanceServer, send_to_running

    app = QApplication(sys.argv)

    # Already running? Hand over the command and exit straight away.
    command = "toggle" if "--toggle" in argv else "show"
    if send_to_running(command):
        logging.info("ODF is already running; sent '%s'", command)
        return 0

    from ui import theme
    from ui.search_window import SearchWindow

    app.setApplicationName("ODF")
    app.setStyle("Fusion")               # consistent rendering on every OS
    app.setFont(theme.font("body"))
    app.setWindowIcon(_app_icon())
    app.setQuitOnLastWindowClosed(False)  # hiding the bar must not quit

    window = SearchWindow()
    server = InstanceServer(app)
    server.command.connect(
        lambda c: window.toggle() if c == "toggle" else window.show_window())
    label = _register_hotkey(window)
    window.hotkey_label = label
    window.bar.hotkey_label = label
    window.bar._update_kbd(window.input.text())
    window.show_window()

    code = app.exec()
    try:
        import keyboard
        keyboard.unhook_all()
    except Exception:
        pass
    return code


def _shortcut_cli(argv):
    """--install-shortcut [binding] / --remove-shortcut (Linux, GNOME)."""
    from utils import linux_shortcut
    if not linux_shortcut.available():
        print("Shortcut setup is for Linux with GNOME. On Windows, Ctrl+K works out of the box.")
        return 1
    if "--remove-shortcut" in argv:
        linux_shortcut.remove()
        print("Removed the ODF shortcut.")
        return 0
    i = argv.index("--install-shortcut")
    binding = argv[i + 1] if len(argv) > i + 1 else linux_shortcut.DEFAULT_BINDING
    linux_shortcut.install(binding)
    print(f"{linux_shortcut.key_cap(binding)} now shows and hides ODF.\n"
          f"It runs: {linux_shortcut.toggle_command()}")
    return 0


def main():
    argv = sys.argv[1:]
    if "--install-shortcut" in argv or "--remove-shortcut" in argv:
        sys.exit(_shortcut_cli(argv))

    log_path = _setup_logging()
    logging.info("ODF starting")
    _check_vcredist()
    try:
        sys.exit(_run(argv))
    except SystemExit:
        raise
    except Exception as exc:
        logging.exception("Fatal error")
        try:
            from PySide6.QtWidgets import QApplication, QMessageBox
            if QApplication.instance():
                QMessageBox.critical(None, "ODF stopped",
                                     f"ODF stopped unexpectedly.\n\n{exc}\n\nLog: {log_path}")
            else:
                _native_error("ODF stopped", f"{exc}\n\nLog: {log_path}")
        except Exception:
            pass
        sys.exit(1)


if __name__ == "__main__":
    main()
