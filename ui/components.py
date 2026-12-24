"""
ODF UI Components
Reusable styled widgets for the search window.
"""

import tkinter as tk
import ttkbootstrap as ttk
from ttkbootstrap.constants import *
from typing import Callable, Optional, List, Dict, Any
import logging
import re

from .theme import get_font_family, get_font_sizes, get_colors

logger = logging.getLogger(__name__)


def passage_snippet(content: str, query: str, limit: int = 170) -> str:
    """Show the query evidence in the passage when words are present."""
    passage = re.sub(r"\s+", " ", content or "").strip()
    if len(passage) <= limit:
        return passage
    terms = sorted(set(re.findall(r"[^\W_]+", query or "")), key=len, reverse=True)
    match = next((found for term in terms
                  if (found := re.search(r"(?<!\w)" + re.escape(term) + r"(?!\w)",
                                         passage, re.IGNORECASE))), None)
    start = max(0, match.start() - 50) if match else 0
    end = min(len(passage), start + limit)
    return ("…" if start else "") + passage[start:end] + ("…" if end < len(passage) else "")


class SearchBar(ttk.Frame):
    """Search input bar with icon and ESC hint."""

    def __init__(
        self,
        parent,
        query_var: tk.StringVar,
        on_type: Callable,
        on_escape: Callable,
        on_voice_toggle: Callable,
        *args,
        **kwargs
    ):
        super().__init__(parent, *args, **kwargs)
        self.query_var = query_var
        self.on_type = on_type
        self.on_escape = on_escape

        font_family = get_font_family()
        sizes = get_font_sizes()
        colors = get_colors(self)

        # Search icon
        self.icon_label = ttk.Label(
            self,
            text="⌕",
            font=(font_family, sizes["search_icon"]),
            foreground=colors["secondary"],
            width=4,
        )
        self.icon_label.pack(side=LEFT, padx=(4, 8))

        # Search entry
        self.entry = ttk.Entry(
            self,
            textvariable=query_var,
            font=(font_family, sizes["title"]),
            style="Search.TEntry",
        )
        self.entry.pack(side=LEFT, fill=X, expand=True, ipady=4)
        self.entry.bind("<KeyRelease>", self._on_key_release)
        self.entry.bind("<Escape>", lambda e: on_escape())
        self.entry.focus()

        self.voice_button = ttk.Button(
            self,
            text="Mic",
            width=6,
            command=on_voice_toggle,
        )
        self.voice_button.pack(side=RIGHT, padx=(6, 4))

        # ESC hint
        self.esc_label = ttk.Label(
            self,
            text="esc",
            font=(font_family, sizes["tiny"]),
            foreground=colors["secondary"],
            background=colors["light"],
            padding=(6, 2),
            borderwidth=1,
            relief="solid",
        )
        self.esc_label.pack(side=RIGHT, padx=(0, 4))
        self.esc_label.bind("<Button-1>", lambda e: on_escape())

    def _on_key_release(self, event):
        self.on_type()

    def focus(self):
        self.entry.focus_set()

    def set_voice_state(self, state: str):
        labels = {"idle": "Mic", "starting": "Wait", "recording": "Stop", "transcribing": "Wait"}
        self.voice_button.configure(text=labels[state],
                                    state=NORMAL if state in ("idle", "recording") else DISABLED)


class ResultRow(ttk.Frame):
    """Single result row in the results list."""

    def __init__(
        self,
        parent,
        index: int,
        result: Dict[str, Any],
        on_select: Callable[[int], None],
        on_open: Callable[[int], None],
        *args,
        **kwargs
    ):
        super().__init__(parent, *args, **kwargs)
        self.index = index
        self.result = result
        self.on_select = on_select
        self.on_open = on_open
        self.is_selected = False

        font_family = get_font_family()
        sizes = get_font_sizes()
        colors = get_colors(self)

        self.configure(style="Result.TFrame", height=112)
        self.pack_propagate(False)

        # Icon
        ext = result.get("filename", "").split(".")[-1].lower()
        icons = {"pdf": "📕", "docx": "📘", "txt": "📄"}
        icon = icons.get(ext, "📄")

        self.icon_label = ttk.Label(
            self,
            text=icon,
            font=(font_family, sizes["icon"]),
            width=4,
        )
        self.icon_label.pack(side=LEFT, padx=(6, 2))

        # Text content
        text_frame = ttk.Frame(self, style="Result.TFrame")
        text_frame.pack(side=LEFT, fill=BOTH, expand=True, pady=5)

        self.name_label = ttk.Label(
            text_frame,
            text=result.get("filename", "Unknown"),
            font=(font_family, sizes["heading"], "bold"),
            foreground=colors["fg"],
            anchor=W,
            wraplength=580,
            justify=LEFT,
            style="ResultName.TLabel",
        )
        self.name_label.pack(fill=X)

        score = max(0, min(100, round(result.get("base_score", 0) * 100)))
        self.reason_label = ttk.Label(
            text_frame,
            text=f"{result.get('match_reason', 'Semantic match')} · similarity {score}%",
            font=(font_family, sizes["small"], "bold"),
            foreground=colors["info"],
            anchor=W,
            style="ResultReason.TLabel",
        )
        self.reason_label.pack(fill=X, pady=(2, 0))

        snippet = passage_snippet(result.get("content", ""), result.get("query", ""))
        self.snippet_label = ttk.Label(
            text_frame,
            text=snippet or "No passage preview available",
            font=(font_family, sizes["small"]),
            foreground=colors["fg"],
            anchor=W,
            justify=LEFT,
            wraplength=580,
            style="ResultSnippet.TLabel",
        )
        self.snippet_label.pack(fill=X, pady=(2, 0))

        # Bind events
        for widget in [self, text_frame, self.name_label, self.reason_label,
                       self.snippet_label, self.icon_label]:
            widget.bind("<Enter>", lambda e, i=index: self.on_select(i))
            widget.bind("<Button-1>", lambda e, i=index: self._on_click(i))

    def _on_click(self, index):
        self.on_select(index)
        self.on_open(index)

    def set_selected(self, selected: bool):
        """Update visual selection state."""
        self.is_selected = selected
        colors = get_colors(self)
        if selected:
            self.configure(style="Selected.TFrame")
            self.name_label.configure(foreground=colors["fg"], style="SelectedName.TLabel")
            self.reason_label.configure(style="SelectedReason.TLabel")
            self.snippet_label.configure(style="SelectedSnippet.TLabel")
        else:
            self.configure(style="Result.TFrame")
            self.name_label.configure(foreground=colors["fg"], style="ResultName.TLabel")
            self.reason_label.configure(style="ResultReason.TLabel")
            self.snippet_label.configure(style="ResultSnippet.TLabel")


class ResultList(ttk.Frame):
    """Scrollable list of result rows."""

    def __init__(
        self,
        parent,
        on_select: Callable[[int], None],
        on_open: Callable[[int], None],
        *args,
        **kwargs
    ):
        super().__init__(parent, *args, **kwargs)
        self.on_select = on_select
        self.on_open = on_open
        self.rows: List[ResultRow] = []
        self.selected_index = -1
        self.configure(style="Result.TFrame")

        # Canvas + scrollbar for smooth scrolling
        self.canvas = tk.Canvas(
            self, highlightthickness=0, borderwidth=0,
            background=get_colors(self)["bg"],
        )
        self.scrollbar = ttk.Scrollbar(self, orient=VERTICAL, command=self.canvas.yview)
        self.canvas.configure(yscrollcommand=self.scrollbar.set)

        self.scrollbar.pack(side=RIGHT, fill=Y)
        self.canvas.pack(side=LEFT, fill=BOTH, expand=True)

        # Inner frame for rows
        self.inner_frame = ttk.Frame(self.canvas, style="Result.TFrame")
        self.canvas_window = self.canvas.create_window((0, 0), window=self.inner_frame, anchor=NW)

        self.inner_frame.bind("<Configure>", self._on_frame_configure)
        self.canvas.bind("<Configure>", self._on_canvas_configure)

        # Mouse wheel scrolling
        self.canvas.bind_all("<MouseWheel>", self._on_mousewheel)
        self.canvas.bind_all("<Button-4>", self._on_mousewheel)
        self.canvas.bind_all("<Button-5>", self._on_mousewheel)

    def _on_frame_configure(self, event):
        self.canvas.configure(scrollregion=self.canvas.bbox("all"))

    def _on_canvas_configure(self, event):
        self.canvas.itemconfig(self.canvas_window, width=event.width)
        for row in self.rows:
            row.name_label.configure(wraplength=max(160, event.width - 95))
            row.snippet_label.configure(wraplength=max(160, event.width - 95))

    def _on_mousewheel(self, event):
        if event.num == 4 or event.delta > 0:
            self.canvas.yview_scroll(-1, "units")
        elif event.num == 5 or event.delta < 0:
            self.canvas.yview_scroll(1, "units")

    def clear(self):
        for row in self.rows:
            row.destroy()
        self.rows.clear()
        self.selected_index = -1

    def add_result(self, index: int, result: Dict[str, Any]):
        row = ResultRow(
            self.inner_frame,
            index,
            result,
            self._on_row_select,
            self._on_row_open,
        )
        row.pack(fill=X, padx=4, pady=2)
        self.rows.append(row)

    def _on_row_select(self, index: int):
        if 0 <= self.selected_index < len(self.rows):
            self.rows[self.selected_index].set_selected(False)
        self.selected_index = index
        if 0 <= index < len(self.rows):
            self.rows[index].set_selected(True)
        self.on_select(index)

    def _on_row_open(self, index: int):
        self.on_open(index)

    def set_results(self, results: List[Dict[str, Any]]):
        self.clear()
        for i, result in enumerate(results):
            self.add_result(i, result)
        if results:
            self._on_row_select(0)

    def set_viewport_height(self, height: int):
        self.canvas.configure(height=height)
        if len(self.rows) * 116 + 8 > height:
            self.scrollbar.pack(side=RIGHT, fill=Y)
        else:
            self.scrollbar.pack_forget()

    def navigate(self, delta: int):
        if not self.rows:
            return
        new_index = max(0, min(self.selected_index + delta, len(self.rows) - 1))
        self._on_row_select(new_index)
        # Scroll to make visible
        row = self.rows[new_index]
        top = row.winfo_y()
        bottom = top + row.winfo_height()
        visible = self.canvas.canvasy(0)
        height = self.canvas.winfo_height()
        if top < visible or bottom > visible + height:
            offset = top if top < visible else bottom - height
            self.canvas.yview_moveto(offset / max(1, self.inner_frame.winfo_height()))


class DetailPanel(ttk.Frame):
    """Right-side detail panel showing file info and preview."""

    def __init__(self, parent, on_open: Callable[[str], None], *args, **kwargs):
        super().__init__(parent, *args, **kwargs)
        self.on_open = on_open
        self.current_result = None

        font_family = get_font_family()
        sizes = get_font_sizes()
        colors = get_colors(self)

        self.configure(style="Detail.TFrame", width=300)
        self.pack_propagate(False)

        # Content frame with padding
        self.content = ttk.Frame(self, style="Detail.TFrame", padding=(16, 16))
        self.content.pack(fill=BOTH, expand=True)

        self._show_placeholder()

    def _show_placeholder(self):
        for widget in self.content.winfo_children():
            widget.destroy()

        font_family = get_font_family()
        sizes = get_font_sizes()
        colors = get_colors(self)

        ttk.Label(
            self.content,
            text="←  select a result",
            font=(font_family, sizes["body"]),
            foreground=colors["secondary"],
            justify=CENTER,
        ).place(relx=0.5, rely=0.44, anchor=CENTER)

    def show_result(self, result: Dict[str, Any]):
        self.current_result = result
        for widget in self.content.winfo_children():
            widget.destroy()

        font_family = get_font_family()
        sizes = get_font_sizes()
        colors = get_colors(self)

        # File icon
        ext = result.get("filename", "").split(".")[-1].lower()
        icons = {"pdf": "📕", "docx": "📘", "txt": "📄"}
        icon = icons.get(ext, "📄")

        ttk.Label(self.content, text=icon, font=(font_family, 40)).pack(anchor=W)

        # Filename
        ttk.Label(
            self.content,
            text=result.get("filename", "Unknown"),
            font=(font_family, sizes["heading"], "bold"),
            foreground=colors["fg"],
            wraplength=260,
            justify=LEFT,
            anchor=W,
            style="DetailTitle.TLabel",
        ).pack(fill=X, pady=(6, 10))

        # Metadata
        meta = result.get("metadata", {})
        size_b = meta.get("size", 0)
        size_str = f"{size_b/1024:.1f} KB" if size_b < 1_048_576 else f"{size_b/1_048_576:.1f} MB"
        mtime = meta.get("modified", 0)
        import datetime
        date_str = datetime.datetime.fromtimestamp(mtime).strftime("%d %b %Y") if mtime else "—"
        score_str = f"{int(result.get('similarity', 0) * 100)}%"

        for label, value in [
            ("Type", ext.upper().lstrip(".") or "—"),
            ("Size", size_str),
            ("Modified", date_str),
            ("Match", score_str),
        ]:
            row = ttk.Frame(self.content, style="Detail.TFrame")
            row.pack(fill=X, pady=2)
            ttk.Label(
                row,
                text=label,
                font=(font_family, sizes["body"]),
                foreground=colors["secondary"],
                width=8,
                anchor=W,
                style="DetailMetaKey.TLabel",
            ).pack(side=LEFT)
            ttk.Label(
                row,
                text=value,
                font=(font_family, sizes["body"]),
                foreground=colors["fg"],
                anchor=W,
                style="DetailMeta.TLabel",
            ).pack(side=LEFT)

        # Separator
        ttk.Separator(self.content).pack(fill=X, pady=(10, 8))

        # Preview
        ttk.Label(
            self.content,
            text="Preview",
            font=(font_family, sizes["body"]),
            foreground=colors["secondary"],
            anchor=W,
        ).pack(fill=X)

        raw = result.get("content", "").strip()
        preview = (raw[:200] + "…") if len(raw) > 200 else raw or "No preview available."
        ttk.Label(
            self.content,
            text=preview,
            font=(font_family, sizes["small"]),
            foreground=colors["secondary"],
            wraplength=260,
            justify=LEFT,
            anchor=NW,
        ).pack(fill=X, pady=(4, 0))

        # Open button
        ttk.Button(
            self.content,
            text="Open File  →",
            style="primary.TButton",
            command=lambda: self.on_open(result.get("file_path", "")),
        ).pack(fill=X, side=BOTTOM, pady=(8, 0))


class Footer(ttk.Frame):
    """Bottom footer with status, progress, and index button."""

    def __init__(
        self,
        parent,
        on_index_click: Callable,
        *args,
        **kwargs
    ):
        super().__init__(parent, *args, **kwargs)
        self.on_index_click = on_index_click

        font_family = get_font_family()
        sizes = get_font_sizes()
        colors = get_colors(self)

        self.configure(style="Footer.TFrame", height=38)
        self.pack_propagate(False)
        self._status_text = ""
        self._indexing = False

        # Status label
        self.status_label = ttk.Label(
            self,
            text="",
            font=(font_family, sizes["body"]),
            foreground=colors["fg"],
            style="Status.TLabel",
        )
        self.status_label.pack(side=LEFT, padx=2)

        # Progress bar
        self.progress = ttk.Progressbar(
            self,
            length=120,
            style="Search.Horizontal.TProgressbar",
            mode="determinate",
        )
        self.progress.pack(side=LEFT, padx=(8, 0))
        self.progress.pack_forget()

        # Index button
        self.index_button = ttk.Button(
            self,
            text="＋  Index Folder",
            style="Index.TButton",
            state=DISABLED,
            command=on_index_click,
        )
        self.index_button.pack(side=RIGHT)

    def set_status(self, text: str):
        self._status_text = text
        if not self._indexing:
            self.status_label.configure(text=text)

    def show_progress(self, show: bool = True, value: float = 0,
                      current: int = 0, total: int = 0, phase: str = ""):
        if show:
            self._indexing = True
            self.progress.pack(side=LEFT, padx=(8, 0))
            self.progress["value"] = max(0, min(100, value * 100))
            if phase:
                self.status_label.configure(text=phase)
            elif total:
                self.status_label.configure(text=f"Indexing {value:.0%} · {current}/{total} files")
            else:
                self.status_label.configure(text=f"Indexing {value:.0%}")
        else:
            self._indexing = False
            self.progress.pack_forget()
            self.progress["value"] = 0
            self.status_label.configure(text=self._status_text)

    def set_index_enabled(self, enabled: bool):
        self.index_button.configure(state=NORMAL if enabled else DISABLED)


class AnimatedWindowMixin:
    """Mixin for smooth window height animations."""

    def __init__(self):
        self._anim_target = 0
        self._anim_current = 0
        self._anim_running = False

    def animate_height(self, target_height: int, duration: int = 200):
        """Animate window height to target."""
        if not hasattr(self, 'root') or not self.root.winfo_exists():
            return

        self._anim_target = target_height
        self._anim_current = self.root.winfo_height()

        if self._anim_current == target_height:
            return

        if self._anim_running:
            return

        self._anim_running = True
        self._animate_step(duration)

    def _animate_step(self, duration: int):
        if not hasattr(self, 'root') or not self.root.winfo_exists():
            self._anim_running = False
            return

        diff = self._anim_target - self._anim_current
        if abs(diff) <= 2:
            self._anim_current = self._anim_target
            self.root.geometry(f"{self.root.winfo_width()}x{self._anim_target}")
            self._anim_running = False
            return

        step = max(3, abs(diff) // 4)
        self._anim_current += step if diff > 0 else -step
        self.root.geometry(f"{self.root.winfo_width()}x{self._anim_current}")

        self.root.after(8, lambda: self._animate_step(duration))
