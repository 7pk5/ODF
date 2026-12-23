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

logger = logging.getLogger(__name__)


class SearchWindow(AnimatedWindowMixin):
    # Layout constants
    WIDTH = 740
    LIST_W = 400
    DETAIL_W = 300
    BAR_H = 64
    FOOTER_H = 38
    IDLE_H = BAR_H + FOOTER_H
    ROW_H = 58
    MAX_ROWS = 6
    MAX_H = BAR_H + FOOTER_H + MAX_ROWS * ROW_H + 2

    def __init__(self, incremental_indexer: IncrementalIndexer):
        super().__init__()
        self.incremental_indexer = incremental_indexer
        self.root: Optional[ttk.Window] = None
        self._ready = False
        self.results: List[Dict[str, Any]] = []
        self.selected_idx = -1
        self.search_timer = None
        self._win_h = self.IDLE_H
        self.query_var = None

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
            self.root.withdraw()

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

    def _build(self, root=None):
        # Create themed window
        self.root = root or ttk.Window(
            title="ODF",
            themename=config.get("theme", DEFAULT_THEME),
            resizable=(False, False),
        )

        self.query_var = tk.StringVar(master=self.root)
        self.root.resizable(False, False)
        # Window setup
        self.root.overrideredirect(sys.platform != "linux")
        self.root.attributes("-topmost", True)
        self.root.attributes("-alpha", 0.96)
        self.root.protocol("WM_DELETE_WINDOW", self.root.withdraw)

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
        self.shell.pack_propagate(False)

        # Bind drag to move
        self.shell.bind("<Button-1>", self._drag_start)
        self.shell.bind("<B1-Motion>", self._drag_move)

        # Search bar
        self.search_bar = SearchBar(
            self.shell,
            self.query_var,
            self._on_type,
            self.root.withdraw,
        )
        self.search_bar.pack(fill=X, padx=14, pady=(14, 0))

        # Footer (always visible)
        self.footer = Footer(self.shell, self._browse_folder)
        self.footer.pack(side=BOTTOM, fill=X, padx=14, pady=(0, 10))

        # Divider (hidden initially)
        self.divider = ttk.Separator(self.shell, orient=HORIZONTAL)

        # Body frame (hidden initially)
        self.body_frame = ttk.Frame(self.shell, style="Result.TFrame")

        # Result list (left)
        self.result_list = ResultList(
            self.body_frame,
            self._on_result_select,
            self._on_result_open,
        )
        self.result_list.pack(side=LEFT, fill=Y, padx=(4, 0), pady=4)

        # Vertical separator
        vsep = ttk.Separator(self.body_frame, orient=VERTICAL)
        vsep.pack(side=LEFT, fill=Y, pady=8, padx=4)

        # Detail panel (right)
        self.detail_panel = DetailPanel(
            self.body_frame,
            self._open_file,
        )
        self.detail_panel.pack(side=RIGHT, fill=Y, pady=0)

        # Keyboard bindings
        self.root.bind("<Escape>", lambda e: self.root.withdraw())
        self.root.bind("<Down>", lambda e: self.result_list.navigate(+1))
        self.root.bind("<Up>", lambda e: self.result_list.navigate(-1))
        self.root.bind("<Return>", lambda e: self._open_selected())

        # Start backend initialization
        self.root.after(50, self._start_backend_init)

    def _center(self):
        sw = self.root.winfo_screenwidth()
        sh = self.root.winfo_screenheight()
        x = (sw - self.WIDTH) // 2
        y = int(sh * 0.20)
        self._win_h = self.IDLE_H
        self.root.geometry(f"{self.WIDTH}x{self._win_h}+{x}+{y}")

    # ── Search handling ─────────────────────────────────────────

    def _on_type(self):
        if not self._ready:
            return
        q = self.query_var.get().strip()
        if self.search_timer:
            self.root.after_cancel(self.search_timer)
            self.search_timer = None
        if len(q) >= 2:
            self.search_timer = self.root.after(280, lambda: self._do_search(q))
        else:
            self._hide_body()
            self.footer.set_status("")

    def _do_search(self, q: str):
        def run():
            res = self.incremental_indexer.vector_search.search(q, top_k=8, group_by_file=True)
            def render_if_current():
                if self.query_var.get().strip() == q:
                    self._render_results(res)

            self.root.after(0, render_if_current)
        threading.Thread(target=run, daemon=True).start()

    # ── Results rendering ───────────────────────────────────────

    def _render_results(self, results: List[Dict[str, Any]]):
        self.results = results
        self.selected_idx = -1

        if not results:
            self._hide_body()
            self.footer.set_status("No results")
            return

        self._show_body()
        self.footer.set_status(f"{len(results)} result{'s' if len(results) > 1 else ''}")

        self.result_list.set_results(results)

        # Animate to show results
        rows = min(len(results), self.MAX_ROWS)
        content_h = rows * self.ROW_H + 8
        target = self.BAR_H + 1 + content_h + self.FOOTER_H
        self.animate_height(min(target, self.MAX_H))

    def _show_body(self):
        self.divider.pack(fill=X, padx=0, pady=0, before=self.footer)
        self.body_frame.pack(fill=X, before=self.footer)

    def _hide_body(self):
        self.body_frame.pack_forget()
        self.divider.pack_forget()
        self.animate_height(self.IDLE_H)

    # ── Selection handling ──────────────────────────────────────

    def _on_result_select(self, index: int):
        self.selected_idx = index
        if 0 <= index < len(self.results):
            self.detail_panel.show_result(self.results[index])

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

        self.footer.show_progress(True, 0)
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
                if total > 0 and (current % 5 == 0 or current == total):
                    pct = current / total
                    self.root.after(0, lambda p=pct: self.footer.show_progress(True, p))
                    self.root.after(0, lambda n=current: self.footer.set_status(f"Indexing {n} / {total}"))

            result = self.incremental_indexer.index_folder(folder_id, progress_callback)

            self.root.after(0, lambda: self.footer.show_progress(False))

            if "error" in result:
                self.root.after(0, lambda: messagebox.showerror("Error", result["error"]))
            else:
                msg = f"Added {result.get('new', 0)}, updated {result.get('modified', 0)}, removed {result.get('deleted', 0)}"
                self.root.after(0, lambda: messagebox.showinfo("Done ✓", msg))
                self.root.after(0, lambda: self.footer.set_status(f"Indexed {folder}"))

        except Exception as ex:
            self.root.after(0, lambda: self.footer.show_progress(False))
            self.root.after(0, lambda: messagebox.showerror("Error", str(ex)))
        finally:
            self.root.after(0, lambda: self.footer.show_progress(False))

    # ── Public API ─────────────────────────────────────────────

    def run(self):
        self.show_window()
        self.root.mainloop()

    def close(self):
        if self.root:
            self.root.quit()
            self.root.destroy()
