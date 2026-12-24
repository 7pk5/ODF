"""
ODF Search Window - ttkbootstrap rewrite
Spotlight-inspired UI: clean, minimal, two-panel layout.
"""

import os
import sys
import threading
import logging
import tkinter as tk
import ttkbootstrap as ttk
from ttkbootstrap.constants import *
from tkinter import filedialog, messagebox
from typing import Optional, Callable, List, Dict, Any

from search_engine import IncrementalIndexer
from utils.config import config
from utils.paths import paths
from .theme import setup_theme, get_colors, DEFAULT_THEME
from .components import (
    SearchBar, ResultList, DetailPanel, Footer, AnimatedWindowMixin
)
from .voice_input import VoiceQuery

logger = logging.getLogger(__name__)


class SearchWindow(AnimatedWindowMixin):
    # The window height is measured from its widgets after Tk lays them out.
    WIDTH = 740
    MIN_WIDTH = 480
    ROW_H = 116
    MAX_ROWS = 10

    def __init__(self, incremental_indexer: IncrementalIndexer):
        super().__init__()
        self.incremental_indexer = incremental_indexer
        self.root: Optional[ttk.Window] = None
        self._ready = False
        self.results: List[Dict[str, Any]] = []
        self.selected_idx = -1
        self.search_timer = None
        self._win_h = 180
        self._idle_h = 180
        self.query_var = None
        self._voice_state = "idle"
        self._voice_recorder = None
        self._voice_cancel = False

        # UI components
        self.search_bar: Optional[SearchBar] = None
        self.result_list: Optional[ResultList] = None
        self.detail_panel: Optional[DetailPanel] = None
        self.footer: Optional[Footer] = None
        self.body_frame: Optional[ttk.Frame] = None
        self.divider: Optional[ttk.Separator] = None

    def toggle_window(self):
        if not self.root:
            self._build()
        elif self.root.state() == "withdrawn":
            self._reveal()
        else:
            self._hide_window()

    def show_window(self):
        if not self.root:
            self._build()
        else:
            self._reveal()

    def _reveal(self):
        self.root.deiconify()
        self.root.lift()
        self.root.focus_force()
        self.search_bar.focus()
        if self._ready:
            self.root.after(350, self._check_empty_db)

    def _hide_window(self):
        if self._voice_state in ("starting", "recording"):
            self._voice_cancel = True
            recorder = self._voice_recorder
            if recorder:
                threading.Thread(target=recorder.cleanup, daemon=True).start()
            self._voice_state = "idle"
            self.search_bar.set_voice_state("idle")
        self.root.withdraw()

    def _build(self, root=None):
        # Create themed window
        self.root = root or ttk.Window(
            title="ODF",
            themename=config.get("theme", DEFAULT_THEME),
            resizable=(True, True),
        )

        self.query_var = tk.StringVar(master=self.root)
        self.root.title("ODF")
        self.root.resizable(True, True)
        # Window setup
        self.root.overrideredirect(sys.platform != "linux")
        self.root.attributes("-topmost", True)
        self.root.attributes("-alpha", 0.96)
        self.root.protocol("WM_DELETE_WINDOW", self._hide_window)

        # Apply theme
        setup_theme(self.root)
        colors = get_colors(self.root)
        self.root.configure(background=colors["bg"])

        self._center()

        # Main container
        self.shell = ttk.Frame(
            self.root,
            style="Result.TFrame",
            padding=1,
        )
        self.shell.pack(fill=BOTH, expand=True)

        # Bind drag to move
        self.shell.bind("<Button-1>", self._drag_start)
        self.shell.bind("<B1-Motion>", self._drag_move)

        # Search bar
        self.search_bar = SearchBar(
            self.shell,
            self.query_var,
            self._on_type,
            self._hide_window,
            self._toggle_voice,
        )
        self.search_bar.pack(fill=X, padx=14, pady=(14, 0))

        # Footer (always visible)
        self.footer = Footer(self.shell, self._browse_folder)
        self.footer.pack(side=BOTTOM, fill=X, padx=14, pady=(0, 10))

        # Divider (hidden initially)
        self.divider = ttk.Separator(self.shell, orient=HORIZONTAL)

        # Body frame (hidden initially)
        self.body_frame = ttk.Frame(self.shell, style="Result.TFrame")

        # A single result column avoids squeezing the list beside metadata.
        self.result_list = ResultList(
            self.body_frame,
            self._on_result_select,
            self._on_result_open,
        )
        self.result_list.pack(fill=BOTH, expand=True, padx=14, pady=4)

        # Keyboard bindings
        self.root.bind("<Escape>", lambda e: self._hide_window())
        self.root.bind("<Down>", lambda e: self.result_list.navigate(+1))
        self.root.bind("<Up>", lambda e: self.result_list.navigate(-1))
        self.root.bind("<Return>", lambda e: self._open_selected())

        self.root.update_idletasks()
        self._idle_h = self.shell.winfo_reqheight()
        self.root.minsize(self.MIN_WIDTH, self._idle_h)
        self._fit_height(self._idle_h, initial=True)

        # Start backend initialization
        self.root.after(50, self._start_backend_init)

    def _toggle_voice(self):
        if self._voice_state == "idle":
            self._voice_state = "starting"
            self._voice_cancel = False
            self.search_bar.set_voice_state("starting")
            self.footer.set_status("Starting microphone…")
            recorder = VoiceQuery()
            self._voice_recorder = recorder
            threading.Thread(target=self._start_voice, args=(recorder,), daemon=True).start()
        elif self._voice_state == "recording":
            self._voice_state = "transcribing"
            self.search_bar.set_voice_state("transcribing")
            self.footer.set_status("Transcribing locally…")
            threading.Thread(target=self._finish_voice, args=(self._voice_recorder,), daemon=True).start()

    def _start_voice(self, recorder):
        try:
            recorder.start()
            self.root.after(0, lambda: self._voice_started(recorder))
        except Exception as exc:
            recorder.cleanup()
            self.root.after(0, lambda e=str(exc), r=recorder: self._voice_done("", e, r))

    def _voice_started(self, recorder):
        if self._voice_cancel or recorder is not self._voice_recorder:
            recorder.cleanup()
            return
        self._voice_state = "recording"
        self.search_bar.set_voice_state("recording")
        self.footer.set_status("Recording… click Stop when finished")
        self.root.after(30000, lambda r=recorder: self._toggle_voice()
                        if self._voice_state == "recording" and self._voice_recorder is r else None)

    def _finish_voice(self, recorder):
        try:
            audio_path = recorder.stop()
            text = VoiceQuery.transcribe(audio_path)
            self.root.after(0, lambda t=text, r=recorder: self._voice_done(t, recorder=r))
        except Exception as exc:
            self.root.after(0, lambda e=str(exc), r=recorder: self._voice_done("", e, r))
        finally:
            recorder.cleanup()

    def _voice_done(self, text, error=None, recorder=None):
        if recorder is not None and recorder is not self._voice_recorder:
            return
        self._voice_state = "idle"
        self._voice_recorder = None
        self.search_bar.set_voice_state("idle")
        if error:
            self.footer.set_status("Voice query unavailable")
            messagebox.showerror("Voice query", error)
        elif text:
            self.query_var.set(text)
            self.search_bar.focus()
            self._on_type()
        else:
            self.footer.set_status("No speech detected")

    def _center(self):
        sw = self.root.winfo_screenwidth()
        sh = self.root.winfo_screenheight()
        x = (sw - self.WIDTH) // 2
        y = int(sh * 0.20)
        self._win_h = 180
        self.root.geometry(f"{self.WIDTH}x{self._win_h}+{x}+{y}")

    def _fit_height(self, height, initial=False):
        """Fit the controls using their measured size, within the screen."""
        screen_limit = max(self._idle_h, self.root.winfo_screenheight() - 100)
        height = min(max(self._idle_h, height), screen_limit)
        self._win_h = height
        width = self.WIDTH if initial else max(self.MIN_WIDTH, self.root.winfo_width())
        self.root.geometry(f"{width}x{height}+{self.root.winfo_x()}+{self.root.winfo_y()}")

    # ── Search handling ─────────────────────────────────────────

    def _on_type(self):
        if not self._ready:
            return
        q = self.query_var.get().strip()
        if self.search_timer:
            self.root.after_cancel(self.search_timer)
            self.search_timer = None
        self.results = []
        self.result_list.clear()
        self._hide_body()
        if len(q) >= 2:
            self.footer.set_status("Searching…")
            self.search_timer = self.root.after(280, lambda: self._do_search(q))
        else:
            self.footer.set_status("")

    def _do_search(self, q: str):
        def run():
            res = self.incremental_indexer.vector_search.search(q, top_k=10, group_by_file=True)
            def render_if_current():
                if self.query_var.get().strip() == q:
                    self._render_results(res)

            self.root.after(0, render_if_current)
        threading.Thread(target=run, daemon=True).start()

    # ── Results rendering ───────────────────────────────────────

    def _render_results(self, results: List[Dict[str, Any]]):
        self.results = results[:self.MAX_ROWS]
        self.selected_idx = -1

        if not self.results:
            self._hide_body()
            query = self.query_var.get().strip()
            if self.incremental_indexer.vector_search.FILENAME_QUERY.fullmatch(query):
                self.footer.set_status("No indexed file with that name")
            else:
                self.footer.set_status("No strong match · try more specific words")
            return

        self.result_list.set_results(self.results)
        rows = len(self.results)
        available = max(self.ROW_H, self.root.winfo_screenheight() - self._idle_h - 100)
        self.result_list.set_viewport_height(min(rows * self.ROW_H + 8, available))
        self._show_body()
        self.footer.set_status(f"{rows} likely match{'es' if rows != 1 else ''}")
        self.root.update_idletasks()
        self._fit_height(self.shell.winfo_reqheight())

    def _show_body(self):
        self.divider.pack(fill=X, padx=0, pady=0, before=self.footer)
        self.body_frame.pack(fill=X, before=self.footer)

    def _hide_body(self):
        self.body_frame.pack_forget()
        self.divider.pack_forget()
        self._fit_height(self._idle_h)

    # ── Selection handling ──────────────────────────────────────

    def _on_result_select(self, index: int):
        self.selected_idx = index
        # The selected filename is highlighted in the list.

    def _on_result_open(self, index: int):
        self._open_selected()

    def _open_selected(self):
        if 0 <= self.selected_idx < len(self.results):
            self._open_file(self.results[self.selected_idx]["file_path"])

    def _open_file(self, file_path: str):
        from utils.open_file import open_file
        open_file(file_path)

    # ── Drag to move ────────────────────────────────────────────

    def _drag_start(self, event):
        self._drag_x, self._drag_y = event.x, event.y

    def _drag_move(self, event):
        if not hasattr(self, "_drag_x"):
            return
        x = self.root.winfo_x() + event.x - self._drag_x
        y = self.root.winfo_y() + event.y - self._drag_y
        self.root.geometry(f"+{x}+{y}")

    # ── Backend initialization ─────────────────────────────────

    def _start_backend_init(self):
        self.footer.set_status("Loading AI model…")
        threading.Thread(target=self._init_backend, daemon=True).start()

    def _init_backend(self):
        try:
            # VectorSearch and Embedder already initialized in IncrementalIndexer
            self._ready = True
            self.root.after(0, self._on_backend_ready)
        except Exception as exc:
            logger.exception("Backend init failed")
            self.root.after(0, lambda e=str(exc): self._on_backend_error(e))

    def _on_backend_ready(self):
        self.footer.set_index_enabled(True)
        stats = self.incremental_indexer.vector_search.get_stats()
        count = stats.get("count", 0)
        self.footer.set_status(f"{count} chunks indexed" if count else "Ready · index a folder to start")
        self._check_empty_db()

    def _on_backend_error(self, msg: str):
        self.footer.set_status("⚠ Model failed to load")
        messagebox.showerror("Startup Error", f"Could not load the AI model:\n\n{msg}")

    def _check_empty_db(self):
        if not self._ready:
            return
        try:
            stats = self.incremental_indexer.vector_search.get_stats()
            if stats.get("count", 0) == 0:
                if messagebox.askyesno(
                    "Welcome to ODF",
                    "No documents indexed yet.\nWould you like to index a folder now?",
                ):
                    self._browse_folder()
        except Exception:
            pass

    # ── Folder indexing ────────────────────────────────────────

    def _browse_folder(self):
        if not self._ready:
            return
        folder = filedialog.askdirectory()
        if not folder:
            return

        # Check for root drive
        norm = os.path.normpath(folder)
        drive, tail = os.path.splitdrive(norm)
        if drive and tail in ("\\", "/", ""):
            proceed = messagebox.askyesno(
                "Large Folder Warning",
                f"You selected an entire drive ({drive}\\).\n\n"
                "Indexing a whole drive can take a very long time and may slow your PC.\n\n"
                "Recommended: select a specific folder (e.g. Documents, Desktop).\n\n"
                "Continue anyway?",
            )
            if not proceed:
                return

        self.start_indexing_folder(folder)

    def start_indexing_folder(self, folder: str):
        if self.footer._indexing:
            return
        self.footer.set_index_enabled(False)
        self.footer.show_progress(True, 0, phase="Scanning folder…")
        threading.Thread(target=self._index_thread, args=(folder,), daemon=True).start()

    def _index_thread(self, folder: str):
        try:
            # Cleanup deleted files first
            removed = self.incremental_indexer.cleanup_all()
            if removed > 0:
                self.root.after(0, lambda r=removed: self.footer.set_status(
                    f"Removed {r} deleted file{'s' if r > 1 else ''} from index"
                ))

            # Add folder to registry
            folder_id = self.incremental_indexer.folder_registry.add_folder(folder)
            if hasattr(self, "on_folder_added"):
                self.on_folder_added(folder_id, folder)

            def progress_callback(current, total, filename):
                pct = current / total if total else 0
                self.root.after(0, lambda p=pct, n=current, t=total:
                                self.footer.show_progress(True, p, n, t))

            result = self.incremental_indexer.index_folder(folder_id, progress_callback)
            if "error" in result:
                self.root.after(0, lambda e=result["error"]: self._index_finished(error=e))
            else:
                self.root.after(0, lambda r=result: self._index_finished(result=r))

        except Exception as ex:
            self.root.after(0, lambda e=str(ex): self._index_finished(error=e))

    def _index_finished(self, result=None, error=None):
        self.footer.show_progress(False)
        self.footer.set_index_enabled(True)
        if error:
            self.footer.set_status("Indexing failed")
            messagebox.showerror("Indexing error", error)
            return
        files = result.get("indexed_files", 0)
        chunks = result.get("indexed_chunks", 0)
        skipped = result.get("errors", 0)
        summary = f"{files} files indexed · {chunks} chunks"
        if skipped:
            summary += f" · {skipped} skipped"
        self.footer.set_status(summary)

    # ── Public API ─────────────────────────────────────────────

    def run(self):
        self.show_window()
        self.root.mainloop()

    def close(self):
        if self.root:
            self.root.quit()
            self.root.destroy()
