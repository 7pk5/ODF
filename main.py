"""
Offline Document Finder (ODF)
A smart AI-powered desktop tool for semantic search of local documents.
"""

import os
import sys
import logging
import threading
import atexit

import keyboard
import ttkbootstrap as ttk

# Optional system tray support
try:
    import pystray
    from PIL import Image, ImageDraw
    TRAY_AVAILABLE = True
except Exception:
    TRAY_AVAILABLE = False
    pystray = None
    Image = None
    ImageDraw = None

from utils.config import config
from utils.paths import paths
from utils.updater import UpdateChecker
from utils.crash_reporter import install_crash_reporter
from utils.open_file import open_file
from search_engine import (
    FileIndexer, VectorSearch, FileManifest, FolderRegistry,
    IncrementalIndexer, WatcherManager, EventProcessor
)
from ui.search_window import SearchWindow
from ui.wizard import WizardDialog
from ui.update_banner import UpdateChecker as UIUpdateChecker, UpdateBanner
from ui.crash_dialog import CrashDialog


APP_VERSION = "1.0.9"
GITHUB_OWNER = "your-org"  # Replace with your GitHub org/user
GITHUB_REPO = "ODF"         # Replace with your repo name


def _setup_logging():
    """Write logs to XDG-compliant log directory."""
    paths.ensure_all_dirs()
    log_path = paths.log_dir / "odf.log"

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


def _check_vcredist():
    """On Windows, ONNX Runtime needs VCREDIST 2019+. Warn early if DLLs are missing."""
    if sys.platform != "win32":
        return
    import ctypes
    missing = [dll for dll in ("msvcp140.dll", "vcruntime140.dll")
               if not ctypes.util.find_library(dll)]
    if missing:
        try:
            import tkinter as tk
            from tkinter import messagebox
            _r = tk.Tk()
            _r.withdraw()
            messagebox.showerror(
                "Missing System Requirement",
                "ODF requires the Microsoft Visual C++ Redistributable (2019 or later),\n"
                "which is not installed on this PC.\n\n"
                "Please download and install it from:\n"
                "https://aka.ms/vs/17/release/vc_redist.x64.exe\n\n"
                "After installing, restart ODF.",
            )
        except Exception:
            pass
        sys.exit(1)


class ODFApp:
    """Main application controller."""

    def __init__(self):
        self.search_window = None
        self.incremental_indexer = None
        self.watcher_manager = None
        self.event_processor = None
        self.update_checker = None
        self.ui_update_checker = None
        self.update_banner = None
        self._tray_icon = None
        self.hotkey = config.get("hotkey", "ctrl+k")
        self._shutdown = False

    def initialize(self):
        """Initialize all core services."""
        # 1. Ensure all directories exist
        paths.ensure_all_dirs()

        # 2. Migrate legacy data if needed
        legacy = paths.get_legacy_paths()
        paths.migrate_legacy(legacy)

        # 3. Initialize core search components
        vector_search = VectorSearch(str(paths.index_dir))
        file_indexer = FileIndexer()
        manifest = FileManifest(paths.manifest_db)
        folder_registry = FolderRegistry(paths.folder_registry_db)

        self.incremental_indexer = IncrementalIndexer(
            vector_search, file_indexer, manifest, folder_registry
        )

        # 4. Initialize file watcher (if enabled)
        if config.get("watcher_enabled", True):
            self.event_processor = EventProcessor(
                self.incremental_indexer,
                debounce_seconds=config.get("watcher_debounce_seconds", 5)
            )
            self.watcher_manager = WatcherManager(
                self.event_processor,
                ignore_patterns=["*.tmp", "*.swp", "*.part", "~*", ".git", "node_modules", "__pycache__"]
            )

        # 5. Initialize update checker
        self.update_checker = UpdateChecker(
            owner=GITHUB_OWNER,
            repo=GITHUB_REPO,
            current_version=APP_VERSION
        )
        self.ui_update_checker = UIUpdateChecker(GITHUB_OWNER, GITHUB_REPO, APP_VERSION)

        # 6. Auto-cleanup on startup (fast)
        self.incremental_indexer.cleanup_all()

        # 7. Auto-index enabled folders (if configured)
        if config.get("auto_index_on_start", False):
            threading.Thread(target=self.incremental_indexer.index_all_enabled, daemon=True).start()

        # 8. Start watchers for enabled folders
        if self.watcher_manager:
            for folder in folder_registry.get_enabled():
                self.watcher_manager.start_watcher(folder["id"], folder["path"])

            self.event_processor.resume()

        # 9. Schedule update check (if enabled)
        if config.get("update_check.enabled", False):
            self.update_checker.check_now(callback=self._on_update_check_result)

    def _on_update_check_result(self, update_info):
        """Handle update check result."""
        if update_info and update_info.get("is_newer"):
            # Store for UI to show
            self._pending_update = update_info
            if self.search_window and self.search_window.root:
                self.search_window.root.after(0, lambda: self._show_update_banner(update_info))

    def _show_update_banner(self, update_info):
        """Show update banner in search window."""
        if self.search_window and hasattr(self.search_window, 'show_update_banner'):
            self.search_window.show_update_banner(update_info)

    def start(self):
        root = ttk.Window(title="ODF", themename=config.get("theme", "darkly"))
        root.withdraw()
        selection = []
        if (not config.get("terms_accepted.date")
                or config.get("terms_accepted.version") != "1.1"):
            wizard = WizardDialog(root, on_complete=selection.append)
            root.wait_window(wizard)
            if not selection:
                root.destroy()
                return
        self.hotkey = config.get("hotkey", "ctrl+k")
        self.initialize()
        self.search_window = SearchWindow(self.incremental_indexer)
        self.search_window._build(root)
        self._after_wizard(selection[0] if selection else None)

    def _after_wizard(self, index_folder):
        """Called after wizard completes."""
        if index_folder:
            self.search_window.root.after(
                150, lambda: self.search_window.start_indexing_folder(index_folder)
            )

        self._launch_main_window()

    def _launch_main_window(self):
        """Create and launch the main search window."""
        if self.watcher_manager:
            self.search_window.on_folder_added = self.watcher_manager.start_watcher

        # Set up update banner callback
        self.search_window.show_update_banner = lambda info: self._create_update_banner(info)

        # Set up settings callback
        self.search_window.open_settings = self._open_settings

        # Register hotkey (requires root on Linux)
        hotkey_ok = False
        try:
            keyboard.add_hotkey(self.hotkey, self.search_window.toggle_window)
            logging.info(f"Global hotkey {self.hotkey} registered")
            hotkey_ok = True
        except Exception as e:
            logging.warning("Could not bind hotkey: %s", e)
            if sys.platform == "linux":
                logging.warning("Global hotkeys require root on Linux. Run with sudo or use tray icon.")

        # Create system tray icon as fallback
        self._tray_icon = None
        if TRAY_AVAILABLE:
            self._create_tray_icon()

        # Start watchers for any folders added after init
        if self.watcher_manager:
            for folder in self.incremental_indexer.folder_registry.get_enabled():
                if not self.watcher_manager.is_watching(folder["id"]):
                    self.watcher_manager.start_watcher(folder["id"], folder["path"])

        # Run main loop
        self.search_window.run()

    def _create_update_banner(self, update_info):
        """Create and show update banner."""
        if self.update_banner:
            self.update_banner.hide()

        self.update_banner = UpdateBanner(
            self.search_window.shell,
            update_info["version"],
            update_info["release_url"],
            update_info.get("changelog", ""),
            on_dismiss=lambda: self.update_checker.mark_notified(update_info["version"])
        )
        self.update_banner.show()

    def _open_settings(self):
        """Open settings dialog."""
        from ui.settings_dialog import SettingsDialog

        def on_save():
            # Reload config and apply changes
            config.load()
            # Update hotkey if changed
            new_hotkey = config.get("hotkey", "ctrl+k")
            if new_hotkey != self.hotkey:
                try:
                    keyboard.remove_hotkey(self.hotkey)
                    keyboard.add_hotkey(new_hotkey, self.search_window.toggle_window)
                    self.hotkey = new_hotkey
                except Exception:
                    pass
            # Update watcher settings
            if self.watcher_manager:
                self.watcher_manager.update_ignore_patterns([
                    "*.tmp", "*.swp", "*.part", "~*", ".git", "node_modules", "__pycache__"
                ])

        dialog = SettingsDialog(
            self.search_window.root,
            self.incremental_indexer.folder_registry,
            on_save=on_save
        )
        def remove_folder(folder_id):
            if self.watcher_manager:
                self.watcher_manager.stop_watcher(folder_id)
            self.incremental_indexer.remove_folder(folder_id)

        dialog.on_remove = remove_folder
        if self.watcher_manager:
            dialog.on_add = self.watcher_manager.start_watcher
        # Add callbacks
        dialog.on_reindex = lambda fid: threading.Thread(
            target=self.incremental_indexer.index_folder, args=(fid,), daemon=True
        ).start()
        dialog.on_check_updates = lambda: self.update_checker.check_now(
            callback=lambda info: self.search_window.root.after(0, lambda: self._show_update_banner(info)) if info else None
        )

    def _create_tray_icon(self):
        """Create system tray icon for opening window."""
        if not TRAY_AVAILABLE:
            return

        # Create a simple icon
        icon_image = Image.new('RGBA', (64, 64), (66, 133, 244, 255))
        draw = ImageDraw.Draw(icon_image)
        draw.ellipse((16, 16, 48, 48), fill=(255, 255, 255, 255))

        def on_tray_click(icon, item):
            if self.search_window:
                self.search_window.toggle_window()

        def on_quit(icon, item):
            self.shutdown()
            icon.stop()
            if self.search_window and self.search_window.root:
                self.search_window.root.quit()

        menu = pystray.Menu(
            pystray.MenuItem("Open ODF", on_tray_click, default=True),
            pystray.MenuItem("Quit", on_quit),
        )

        self._tray_icon = pystray.Icon("ODF", icon_image, "ODF - Offline Document Finder", menu)

        # Run tray in background thread
        def run_tray():
            try:
                self._tray_icon.run()
            except NotImplementedError:
                logging.info("Tray backend unavailable; search window remains usable")
            except Exception as exc:
                logging.warning("Tray unavailable: %s", exc)

        tray_thread = threading.Thread(target=run_tray, daemon=True)
        tray_thread.start()

    def shutdown(self):
        """Clean shutdown."""
        if self._shutdown:
            return
        self._shutdown = True

        logging.info("Shutting down ODF")

        # Stop watchers
        if self.watcher_manager:
            self.watcher_manager.stop_all()

        # Pending changes are replayed from SQLite on startup
        if self.event_processor:
            self.event_processor.stop()

        # Stop tray icon
        if self._tray_icon:
            try:
                self._tray_icon.stop()
            except Exception:
                pass

        # Unhook hotkey
        try:
            keyboard.unhook_all()
        except Exception:
            pass

        logging.info("ODF shutdown complete")


def main():
    if "--check-install" in sys.argv:
        import tkinter
        from search_engine.embedder import Embedder
        print(f"ODF {APP_VERSION} | Tk {tkinter.TkVersion}")
        if "--check-ui" in sys.argv:
            root = ttk.Window(title="ODF")
            root.withdraw()
            try:
                wizard = WizardDialog(root)
                wizard.update_idletasks()
                wizard.destroy()
                window = SearchWindow(None)
                window._build(root)
                root.update_idletasks()
            finally:
                root.destroy()
        if "--check-model" in sys.argv:
            assert Embedder().embed_text("offline search").size == 384
        if "--check-voice" in sys.argv:
            from faster_whisper import WhisperModel
            WhisperModel("base", device="cpu", compute_type="int8",
                         download_root=str(paths.model_cache_dir / "whisper"),
                         local_files_only=True)
        return
    config.set_config_path(str(paths.config_dir / "config.json"))
    paths.update_from_config(config.load())
    log_path = _setup_logging()
    logging.info("ODF starting v%s", APP_VERSION)
    _check_vcredist()

    # Install crash reporter
    crash_reporter = install_crash_reporter(APP_VERSION)

    # Custom crash callback to show dialog
    def show_crash_dialog(crash_data):
        try:
            import tkinter as tk
            root = tk.Tk()
            root.withdraw()
            dialog = CrashDialog(
                root,
                crash_data,
                support_email="support@odf.example.com",
            )
            root.mainloop()
        except Exception:
            pass

    if crash_reporter:
        crash_reporter._ui_callback = show_crash_dialog

    app = ODFApp()

    def cleanup():
        app.shutdown()

    atexit.register(cleanup)

    try:
        app.start()

    except Exception as exc:
        logging.exception("Fatal error")
        try:
            import tkinter as tk
            from tkinter import messagebox
            root = tk.Tk()
            root.withdraw()
            messagebox.showerror(
                "ODF — Fatal Error",
                f"ODF crashed unexpectedly.\n\nError: {exc}\n\nLog: {paths.log_dir / 'odf.log'}",
            )
        except Exception:
            pass
        sys.exit(1)


if __name__ == "__main__":
    main()
