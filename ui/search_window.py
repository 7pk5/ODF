"""
ODF Search Window (PySide6)

A floating search bar with a results panel below it, styled by the ODF design
system (ui/design/tokens.json → ui/theme.py). The engine layer is unchanged:
model loading, searching and indexing run on background threads and report
back to the Qt main thread through signals.
"""

import hashlib
import logging
import os
import threading

from PySide6.QtCore import QObject, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QGuiApplication
from PySide6.QtWidgets import (
    QApplication, QFileDialog, QFrame, QGraphicsDropShadowEffect, QHBoxLayout,
    QMessageBox, QScrollArea, QSizePolicy, QStackedWidget, QVBoxLayout, QWidget,
)

from search_engine.file_indexer import FileIndexer
from search_engine.vector_search import VectorSearch
from ui import theme
from ui.components import (
    Button, EmptyState, FilterChips, PreviewPane, ResultRow, SearchBar,
    StatusPill, hairline, progress_bar, query_terms, text_label,
)
from platforms import model_cache_dir, open_file, open_folder

log = logging.getLogger(__name__)

MAX_FILES = 12          # unique files shown per query
DEBOUNCE_MS = 280       # wait after the last keystroke
MIN_QUERY = 2           # characters before searching


class Bridge(QObject):
    """Signals emitted from worker threads, delivered on the Qt main thread."""
    ready = Signal(int)                 # files in index
    failed = Signal(str)
    results = Signal(int, str, list)    # seq, query, results
    progress = Signal(int, int)         # done, total
    indexed = Signal(int)               # files in index after the run
    index_failed = Signal(str)
    index_empty = Signal()
    toggle = Signal()                   # from the global-hotkey thread


class SearchWindow(QWidget):
    WIDTH = 860          # panel width; the window adds room for the bar's shadow
    CONTENT_H = 420      # results + preview height
    PREVIEW_W = 360
    EMPTY_H = 168       # empty-state height

    def __init__(self, hotkey_label: str = ""):
        super().__init__()
        self.hotkey_label = hotkey_label
        self.vector_search = None
        self.file_indexer = None
        self.backend = "loading"        # loading | ready | failed
        self.files_in_index = 0
        self.index_pct = None           # None when not indexing
        self.results_all = []
        self.results_shown = []
        self.rows = []
        self.selected = -1
        self._seq = 0
        self._last_query = ""

        self.bridge = Bridge()
        self.bridge.ready.connect(self._on_ready)
        self.bridge.failed.connect(self._on_failed)
        self.bridge.results.connect(self._on_results)
        self.bridge.progress.connect(self._on_progress)
        self.bridge.indexed.connect(self._on_indexed)
        self.bridge.index_failed.connect(self._on_index_failed)
        self.bridge.index_empty.connect(self._on_index_empty)
        self.bridge.toggle.connect(self.toggle)

        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.setInterval(DEBOUNCE_MS)
        self.timer.timeout.connect(self._search_now)

        self._build()
        self.apply_theme()
        hints = QGuiApplication.styleHints()
        if hasattr(hints, "colorSchemeChanged"):
            hints.colorSchemeChanged.connect(lambda *_: self.apply_theme())

        QTimer.singleShot(50, self._start_backend)

    # ── Build ────────────────────────────────────────────────────

    def _build(self):
        self.setObjectName("Root")
        self.setWindowTitle("ODF")
        self.setWindowFlags(Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Window)
        self.setAttribute(Qt.WA_TranslucentBackground)

        root = QVBoxLayout(self)
        root.setContentsMargins(28, 16, 28, 28)   # room for shadow-float
        root.setSpacing(theme.SPACE["space-2"])
        root.setSizeConstraint(QVBoxLayout.SetFixedSize)

        # SearchBar — the only element with a shadow
        self.bar = SearchBar(self.hotkey_label)
        self.bar.setFixedWidth(self.WIDTH)
        self.shadow = QGraphicsDropShadowEffect(self.bar)
        self.bar.setGraphicsEffect(self.shadow)
        self.input = self.bar.input
        self.input.textChanged.connect(self._on_type)
        self.input.installEventFilter(self)
        root.addWidget(self.bar)

        # Panel: [chips + count] / content / footer
        self.panel = QFrame()
        self.panel.setObjectName("Panel")
        self.panel.setFixedWidth(self.WIDTH)
        pl = QVBoxLayout(self.panel)
        pl.setContentsMargins(1, 1, 1, 1)
        pl.setSpacing(0)

        self.body = QWidget()
        bl = QVBoxLayout(self.body)
        bl.setContentsMargins(0, 0, 0, 0)
        bl.setSpacing(0)

        top = QWidget()
        tl = QHBoxLayout(top)
        tl.setContentsMargins(16, 12, 16, 12)
        tl.setSpacing(theme.SPACE["space-2"])
        self.chips = FilterChips()
        self.chips.changed.connect(self._render)
        self.count_lbl = text_label("", "meta", muted=True)
        tl.addWidget(self.chips, 1)
        tl.addWidget(self.count_lbl)
        self.top = top
        bl.addWidget(top)
        bl.addWidget(hairline())

        self.stack = QStackedWidget()
        self.stack.setFixedHeight(self.CONTENT_H)

        # page 0: results list + preview
        content = QWidget()
        cl = QHBoxLayout(content)
        cl.setContentsMargins(8, 8, 12, 12)
        cl.setSpacing(theme.SPACE["space-2"])
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.list_host = QWidget()
        self.list_host.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.list_host.setObjectName("ResultsHost")
        self.list_lay = QVBoxLayout(self.list_host)
        self.list_lay.setContentsMargins(0, 0, 4, 0)
        self.list_lay.setSpacing(2)
        self.list_lay.addStretch(1)
        self.scroll.setWidget(self.list_host)
        cl.addWidget(self.scroll, 1)

        self.preview = PreviewPane()
        self.preview.setFixedWidth(self.PREVIEW_W)
        self.preview.open_clicked.connect(self._open_selected)
        self.preview.folder_clicked.connect(self._open_selected_folder)
        self.preview.copy_clicked.connect(self._copy_selected_path)
        cl.addWidget(self.preview)
        self.stack.addWidget(content)

        # page 1: empty state
        self.empty = EmptyState()
        self.stack.addWidget(self.empty)
        bl.addWidget(self.stack)
        pl.addWidget(self.body)

        # Footer: IndexStatus · privacy line · actions
        footer = QFrame()
        footer.setObjectName("Footer")
        fl = QHBoxLayout(footer)
        fl.setContentsMargins(12, 8, 12, 8)
        fl.setSpacing(theme.SPACE["space-3"])
        self.pill = StatusPill()
        self.progress = progress_bar()
        self.progress.hide()
        privacy = text_label("Everything stays on this laptop.", "meta", muted=True)
        self.add_btn = Button("Add folder", "secondary")
        self.add_btn.setEnabled(False)
        self.add_btn.clicked.connect(self._add_folder)
        quit_btn = Button("Quit", "ghost")
        quit_btn.clicked.connect(QApplication.quit)
        fl.addWidget(self.pill)
        fl.addWidget(self.progress, 0, Qt.AlignVCenter)
        fl.addStretch(1)
        fl.addWidget(privacy)
        fl.addWidget(self.add_btn)
        fl.addWidget(quit_btn)
        pl.addWidget(footer)

        root.addWidget(self.panel)
        self.body.hide()

    # ── Theme ────────────────────────────────────────────────────

    @staticmethod
    def detect_theme() -> str:
        forced = os.environ.get("ODF_THEME", "").lower()
        if forced in ("light", "dark"):
            return forced
        hints = QGuiApplication.styleHints()
        if hasattr(hints, "colorScheme") and hints.colorScheme() == Qt.ColorScheme.Dark:
            return "dark"
        return "light"   # light is the system's default

    def apply_theme(self):
        self.theme = self.detect_theme()
        self.colors = theme.colors(self.theme)
        app = QApplication.instance()
        app.setPalette(theme.palette(self.theme))
        app.setStyleSheet(theme.stylesheet(self.theme))
        blur, dy, col = theme.shadow(self.theme)
        self.shadow.setBlurRadius(blur)
        self.shadow.setOffset(0, dy)
        self.shadow.setColor(col)
        self.bar.icon.color = QColor(self.colors["ink-muted"])
        self.bar.icon.update()
        self.pill.set_colors(self.colors)
        if self.results_shown:           # highlights are inline colours
            self._render(keep_selection=True)
        log.info("Theme: %s", self.theme)

    # ── Window lifecycle ─────────────────────────────────────────

    def set_hotkey_label(self, label: str):
        """Show the global shortcut (e.g. "Super K") as a key cap in the search
        bar. An empty label means there is no hotkey, so Esc on an empty search
        minimises instead of hiding (nothing could bring the window back)."""
        self.hotkey_label = label
        self.bar.hotkey_label = label
        self.bar._update_kbd(self.input.text())

    def show_window(self):
        if not self.isVisible():
            self._center()
        self.showNormal()
        self.raise_()
        self.activateWindow()
        self.input.setFocus()
        self.input.selectAll()

    def toggle(self):
        # Wayland never lets an app raise itself, so "visible but behind
        # another window" can't be fixed by showing again: hide instead.
        wayland = QGuiApplication.platformName().startswith("wayland")
        log.info("toggle: visible=%s active=%s", self.isVisible(), self.isActiveWindow())
        if self.isVisible() and not self.isMinimized() and (self.isActiveWindow() or wayland):
            self.hide()
        else:
            self.show_window()

    def _center(self):
        screen = QGuiApplication.primaryScreen()
        if not screen:
            return
        g = screen.availableGeometry()
        self.adjustSize()
        self.move(g.x() + (g.width() - self.width()) // 2, g.y() + int(g.height() * 0.18))

    def changeEvent(self, e):
        # whenever the window becomes active, typing goes to the search bar
        if e.type() == e.Type.ActivationChange and self.isActiveWindow():
            self.input.setFocus()
        super().changeEvent(e)

    def mousePressEvent(self, e):
        # drag the window from any empty area (works on Wayland too)
        if e.button() == Qt.LeftButton and self.windowHandle():
            self.windowHandle().startSystemMove()

    # ── Keyboard ─────────────────────────────────────────────────

    def eventFilter(self, obj, ev):
        if obj is self.input and ev.type() == ev.Type.KeyPress:
            key, mods = ev.key(), ev.modifiers()
            if key == Qt.Key_Down:
                self._select(self.selected + 1)
                return True
            if key == Qt.Key_Up:
                self._select(self.selected - 1)
                return True
            if key in (Qt.Key_Return, Qt.Key_Enter):
                if mods & Qt.ControlModifier:
                    self._open_selected_folder()
                else:
                    self._open_selected()
                return True
            if key == Qt.Key_Escape:
                if self.input.text():
                    self.input.clear()
                elif self.hotkey_label:
                    self.hide()
                else:
                    self.showMinimized()   # no hotkey to bring it back
                return True
        return super().eventFilter(obj, ev)

    # ── Backend ──────────────────────────────────────────────────

    def _start_backend(self):
        try:
            mdir = model_cache_dir()
            has_model = any(os.scandir(mdir))
        except OSError:
            has_model = False
        self.pill.set_state("accent", "Getting ready" if has_model
                            else "Downloading the search model · 130 MB, one time")
        threading.Thread(target=self._init_backend, daemon=True).start()

    def _init_backend(self):
        try:
            self.vector_search = VectorSearch()
            self.file_indexer = FileIndexer()
            self.bridge.ready.emit(len(self.vector_search.get_all_source_paths()))
        except Exception as exc:
            log.exception("Backend init failed")
            self.bridge.failed.emit(str(exc))

    def _on_ready(self, files):
        self.backend = "ready"
        self.files_in_index = files
        self.add_btn.setEnabled(True)
        self._update_pill()
        if len(self.input.text().strip()) >= MIN_QUERY:
            self._search_now()
        self._refresh_body()

    def _on_failed(self, msg):
        self.backend = "failed"
        self.pill.set_state("danger", "Search model failed to load")
        QMessageBox.critical(self, "ODF",
                             f"The search model could not load.\n\n{msg}\n\n"
                             "Details are in odf.log.")

    def _update_pill(self):
        if self.index_pct is not None:
            self.pill.set_state("accent", f"Reading files · {self.index_pct}%")
        elif self.backend == "ready" and self.files_in_index:
            n = self.files_in_index
            self.pill.set_state("success", f"Up to date · {n} file{'s' if n != 1 else ''}")
        elif self.backend == "ready":
            self.pill.set_state("success", "Ready")

    # ── Search ───────────────────────────────────────────────────

    def _on_type(self, *_):
        self.timer.start()
        if len(self.input.text().strip()) < MIN_QUERY:
            self.timer.stop()
            self._seq += 1               # drop any in-flight result
            self.results_all = []
            self.chips.reset()
            self._refresh_body()

    def _search_now(self):
        q = self.input.text().strip()
        if len(q) < MIN_QUERY or self.backend != "ready":
            return
        self._seq += 1
        seq = self._seq
        threading.Thread(target=self._search_thread, args=(seq, q), daemon=True).start()

    def _search_thread(self, seq, q):
        try:
            raw = self.vector_search.search(q, top_k=MAX_FILES * 3)
        except Exception:
            log.exception("Search failed")
            raw = []
        # search() returns chunks; keep the best chunk per file
        seen, files = set(), []
        ql = q.lower()
        for r in raw:
            path = r.get("file_path")
            if not path or path in seen:
                continue
            seen.add(path)
            name = (r.get("filename") or "").lower()
            if ql in name:
                r["reason"] = "Matched by name"
            elif ql in (r.get("content") or "").lower():
                r["reason"] = "Matched by words"
            else:
                r["reason"] = "Matched by meaning"
            files.append(r)
            if len(files) >= MAX_FILES:
                break
        self.bridge.results.emit(seq, q, files)

    def _on_results(self, seq, q, files):
        if seq != self._seq:
            return                       # a newer query is on its way
        self._last_query = q
        self.results_all = files
        self._render(keep_selection=False)

    # ── Rendering ────────────────────────────────────────────────

    def _show_page(self, page):
        """0 = results + preview (tall), 1 = empty state (compact)."""
        self.stack.setCurrentIndex(page)
        self.stack.setFixedHeight(self.CONTENT_H if page == 0 else self.EMPTY_H)

    def _refresh_body(self):
        """Decide what the panel shows for the current state."""
        q = self.input.text().strip()
        searching = len(q) >= MIN_QUERY
        if not searching:
            if self.backend == "ready" and not self.files_in_index:
                self.top.hide()
                if self.index_pct is not None:
                    self.empty.show_message("Reading your files",
                                            f"Still reading {self.index_pct}% of your files. "
                                            "Results will improve.")
                else:
                    self.empty.show_message("No folders added yet",
                                            "Add a folder and ODF will read the PDF and Word "
                                            "files inside it. Then describe what a file is about.")
                self._show_page(1)
                self.body.show()
            else:
                self.body.hide()
            return
        self.top.show()
        self.body.show()

    def _render(self, keep_selection=False):
        prev_path = None
        if keep_selection and 0 <= self.selected < len(self.results_shown):
            prev_path = self.results_shown[self.selected].get("file_path")

        self.chips.update_counts(self.results_all)
        self.results_shown = [r for r in self.results_all if self.chips.keep(r)]
        n = len(self.results_shown)
        self.count_lbl.setText(f"{n} file{'s' if n != 1 else ''}" if self.results_all else "")

        for row in self.rows:
            # take it out of the layout now; deleteLater alone leaves it there
            # until the next event-loop pass, pushing new rows down
            self.list_lay.removeWidget(row)
            row.hide()
            row.deleteLater()
        self.rows = []
        self.selected = -1

        q = self.input.text().strip()
        if len(q) < MIN_QUERY:
            self._refresh_body()
            return

        if not self.results_shown:
            if self.results_all:
                self.empty.show_message("Nothing matches these filters",
                                        f"Clear a filter to see all {len(self.results_all)} files.")
            elif self.index_pct is not None:
                self.empty.show_message("Nothing matches yet",
                                        f"Still reading {self.index_pct}% of your files. "
                                        "Results will improve.")
            else:
                self.empty.show_message("Nothing matches yet",
                                        "Describe what is inside the file, not its name.")
            self._show_page(1)
            self._refresh_body()
            return

        terms = query_terms(q)
        for i, res in enumerate(self.results_shown):
            row = ResultRow(i, res, terms, self.colors)
            row.clicked.connect(self._on_row_click)
            row.activated.connect(lambda i: (self._select(i), self._open_selected()))
            self.list_lay.insertWidget(self.list_lay.count() - 1, row)
            self.rows.append(row)
        self._show_page(0)
        self._refresh_body()
        self.scroll.verticalScrollBar().setValue(0)

        idx = 0
        if prev_path:
            idx = next((i for i, r in enumerate(self.results_shown)
                        if r.get("file_path") == prev_path), 0)
        self._select(idx)

    def _on_row_click(self, idx):
        self._select(idx)
        self.input.setFocus()

    def _select(self, idx):
        if not self.rows:
            return
        idx = max(0, min(idx, len(self.rows) - 1))
        if 0 <= self.selected < len(self.rows):
            self.rows[self.selected].set_selected(False)
        self.selected = idx
        row = self.rows[idx]
        row.set_selected(True)
        # rows may not be laid out yet right after a render
        QTimer.singleShot(0, lambda r=row: r in self.rows and
                          self.scroll.ensureWidgetVisible(r, 0, 8))
        self.preview.show_result(self.results_shown[idx],
                                 query_terms(self.input.text()), self.colors)

    # ── Actions ──────────────────────────────────────────────────

    def _selected_path(self):
        if 0 <= self.selected < len(self.results_shown):
            return self.results_shown[self.selected].get("file_path")
        return None

    def _open_selected(self):
        path = self._selected_path()
        if path:
            open_file(path)

    def _open_selected_folder(self):
        path = self._selected_path()
        if path:
            open_folder(os.path.dirname(path))

    def _copy_selected_path(self):
        path = self._selected_path()
        if path:
            QApplication.clipboard().setText(path)
            self.preview.copy_btn.setText("Copied")
            QTimer.singleShot(1500, lambda: self.preview.copy_btn.setText("Copy path"))

    # ── Indexing ─────────────────────────────────────────────────

    def _add_folder(self):
        if self.backend != "ready" or self.index_pct is not None:
            return
        folder = QFileDialog.getExistingDirectory(self, "Add folder")
        self.input.setFocus()
        if not folder:
            return
        norm = os.path.normpath(folder)
        drive, tail = os.path.splitdrive(norm)
        if norm == os.sep or (drive and tail in ("\\", "/", "")):
            answer = QMessageBox.question(
                self, "ODF",
                f"{norm} is a whole drive. Reading all of it can take a long time "
                "and slow this laptop down.\n\nA folder such as Documents is faster. "
                "Add the whole drive anyway?")
            if answer != QMessageBox.Yes:
                return
        self.index_pct = 0
        self.add_btn.setEnabled(False)
        self.progress.setValue(0)
        self.progress.show()
        self._update_pill()
        self._refresh_body()
        threading.Thread(target=self._index_thread, args=(folder,), daemon=True).start()

    def _index_thread(self, folder):
        try:
            vs, fi = self.vector_search, self.file_indexer
            vs.cleanup_deleted_files()
            files = fi.scan_directory(folder)
            if not files:
                self.bridge.index_empty.emit()
                return
            existing = vs.get_all_ids()

            def is_new(f):
                try:
                    mt = os.stat(f).st_mtime
                except OSError:
                    return False
                return hashlib.md5(f"{f}_{mt}".encode()).hexdigest() not in existing

            total = sum(1 for f in files if is_new(f))
            if total:
                def on_progress(i, _name):
                    if i % 3 == 0 or i == total:
                        self.bridge.progress.emit(i, total)
                vs.add_documents(fi.process_files(files, existing_ids=existing),
                                 progress_callback=on_progress)
            self.bridge.indexed.emit(len(vs.get_all_source_paths()))
        except Exception as exc:
            log.exception("Indexing failed")
            self.bridge.index_failed.emit(str(exc))

    def _on_progress(self, done, total):
        pct = int(done * 100 / max(1, total))
        self.index_pct = min(pct, 99)
        self.progress.setValue(int(done * 1000 / max(1, total)))
        self._update_pill()
        if not self.files_in_index:
            self._refresh_body()

    def _end_indexing(self):
        self.index_pct = None
        self.progress.hide()
        self.add_btn.setEnabled(True)

    def _on_indexed(self, files):
        self._end_indexing()
        self.files_in_index = files
        self._update_pill()
        self._refresh_body()
        if len(self.input.text().strip()) >= MIN_QUERY:
            self._search_now()

    def _on_index_empty(self):
        self._end_indexing()
        self._update_pill()
        self._refresh_body()
        QMessageBox.information(self, "ODF", "That folder has no PDF or Word files.")

    def _on_index_failed(self, msg):
        self._end_indexing()
        self.pill.set_state("danger", "Could not read that folder")
        QMessageBox.warning(self, "ODF", f"Could not read that folder.\n\n{msg}")
