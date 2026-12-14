"""
ODF design-system components, built with PySide6.

Each class maps to a component in ui/design (SearchBar, ResultRow, FileBadge,
FilterChips, PreviewPane, IndexStatus, EmptyState, Button). Styling lives in
ui/theme.py; these classes only build structure and set fonts and properties.
"""

import datetime
import html
import os
import re

from PySide6.QtCore import QPointF, Qt, Signal
from PySide6.QtGui import QColor, QFontMetrics, QPainter, QPen
from PySide6.QtWidgets import (
    QFrame, QHBoxLayout, QLabel, QLineEdit, QProgressBar, QPushButton,
    QScrollArea, QSizePolicy, QVBoxLayout, QWidget,
)

from ui import theme

# ── Helpers ──────────────────────────────────────────────────────

_STOPWORDS = {
    "the", "and", "for", "from", "with", "that", "this", "about", "into", "are",
    "was", "were", "has", "have", "had", "my", "our", "your", "its", "not",
    "but", "all", "any", "can", "one", "out", "who", "what", "when", "where",
    "which", "how", "last", "file", "files", "document", "documents",
}


def repolish(w: QWidget):
    """Re-apply the stylesheet after a dynamic property changes."""
    for x in [w, *w.findChildren(QWidget)]:
        x.style().unpolish(x)
        x.style().polish(x)
    w.update()


def query_terms(query: str):
    """Words worth highlighting: 3+ chars, not stop words."""
    words = re.findall(r"[\w\-]+", query.lower())
    return [w for w in dict.fromkeys(words) if len(w) >= 3 and w not in _STOPWORDS]


def highlight_html(text: str, terms, colors: dict) -> str:
    """Escape text and wrap matched terms in the `highlight` token."""
    safe = html.escape(text)
    if not terms:
        return safe
    alts = "|".join(re.escape(html.escape(t)) for t in sorted(terms, key=len, reverse=True))
    pattern = re.compile(rf"\b(?:{alts})", re.IGNORECASE)
    style = f"background-color:{colors['highlight']}; color:{colors['ink']};"
    return pattern.sub(lambda m: f'<span style="{style}">{m.group(0)}</span>', safe)


_LONG_RUN = re.compile(r"\S{24,}")


def soft_wrap(text: str, every: int = 16) -> str:
    """Let very long unbroken runs wrap. PDFs often lose spaces (references,
    URLs, "conferenceonMachineLearning(ICML-13),pp.1139"), and a QLabel cannot
    wrap such a run, so it would widen its row past the list. A zero-width
    space every few characters gives the text engine a place to break."""
    return _LONG_RUN.sub(
        lambda m: "\u200b".join(m.group(0)[i:i + every]
                                for i in range(0, len(m.group(0)), every)), text)


def chunk_text(res: dict) -> str:
    """Chunk text; later chunks start inside the previous chunk's overlap,
    often mid-word, so drop that partial word."""
    text = res.get("content", "") or ""
    if (res.get("metadata") or {}).get("chunk_index"):
        cut = text.find(" ")
        if 0 <= cut < 30:
            text = "…" + text[cut + 1:]
    return text


def make_snippet(content: str, terms, length: int = 120) -> str:
    """A short window of the chunk around the first matched term."""
    content = content or ""
    lower = content.lower()
    pos = min((p for p in (lower.find(t) for t in terms) if p >= 0), default=-1)
    if pos < 0:
        start = 0
    else:
        start = max(0, pos - length // 3)
        # don't start mid-word
        space = content.rfind(" ", 0, start)
        start = space + 1 if space >= 0 and start - space < 20 else start
    end = min(len(content), start + length)
    space = content.find(" ", end)
    end = space if 0 <= space - end < 20 else end
    out = content[start:end].strip().lstrip(",;:.)-— ")
    return ("…" if start > 0 else "") + out + ("…" if end < len(content) else "")


def short_date(ts) -> str:
    """Mar 14 · 3 days ago · Today — short and local."""
    try:
        d = datetime.datetime.fromtimestamp(float(ts))
    except (TypeError, ValueError, OSError):
        return ""
    days = (datetime.date.today() - d.date()).days
    if days == 0:
        return "Today"
    if days == 1:
        return "Yesterday"
    if 1 < days < 7:
        return f"{days} days ago"
    if d.year == datetime.date.today().year:
        return f"{d:%b} {d.day}"
    return f"{d:%b} {d.day}, {d.year}"


def short_size(n) -> str:
    try:
        n = float(n)
    except (TypeError, ValueError):
        return ""
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024 or unit == "GB":
            return f"{n:.0f} {unit}" if unit in ("B", "KB") else f"{n:.1f} {unit}"
        n /= 1024


def display_folder(path: str) -> str:
    folder = os.path.dirname(path or "")
    home = os.path.expanduser("~")
    if folder.startswith(home):
        folder = "~" + folder[len(home):]
    return folder.replace("\\", "/")


_BADGES = {
    ".pdf": "PDF", ".doc": "DOC", ".docx": "DOC", ".xls": "XLS", ".xlsx": "XLS",
    ".ppt": "PPT", ".pptx": "PPT", ".txt": "TXT", ".png": "IMG", ".jpg": "IMG",
    ".jpeg": "IMG", ".mp4": "VID", ".mp3": "AUD", ".zip": "ZIP", ".msg": "MSG",
}


def badge_label(filename: str) -> str:
    ext = os.path.splitext(filename or "")[1].lower()
    return _BADGES.get(ext, ext[1:4].upper() or "?")


# ── Primitives ───────────────────────────────────────────────────


class ElidedLabel(QLabel):
    """A single-line label that truncates (middle for paths, right for titles)."""

    def __init__(self, text="", mode=Qt.ElideRight, parent=None):
        super().__init__(parent)
        self._full = text
        self._mode = mode
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
        self.setMinimumWidth(10)
        self.setToolTip(text)
        self._refresh()

    def setFullText(self, text):
        self._full = text
        self.setToolTip(text)
        self._refresh()

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._refresh()

    def _refresh(self):
        w = max(10, self.width())
        super().setText(QFontMetrics(self.font()).elidedText(self._full, self._mode, w))


def Button(text: str, kind: str = "secondary", parent=None) -> QPushButton:
    """Button in three weights: primary, secondary, ghost."""
    b = QPushButton(text, parent)
    b.setProperty("kind", kind)
    b.setFont(theme.font("button"))
    b.setCursor(Qt.PointingHandCursor)
    b.setFocusPolicy(Qt.TabFocus)   # clicks never steal focus from the search bar
    return b


def hairline(vertical=False) -> QFrame:
    f = QFrame()
    f.setObjectName("Hairline")
    if vertical:
        f.setFixedWidth(1)
    else:
        f.setFixedHeight(1)
    return f


def text_label(text="", style="body", muted=False, wrap=False) -> QLabel:
    lbl = QLabel(text)
    lbl.setFont(theme.font(style))
    if muted:
        lbl.setProperty("muted", True)
    lbl.setWordWrap(wrap)
    return lbl


class SearchIcon(QWidget):
    """Lucide `search`, outline, 1.5px stroke, drawn in ink-muted."""

    def __init__(self, size=20, parent=None):
        super().__init__(parent)
        self.setFixedSize(size, size)
        self.color = QColor("#888")

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        s = self.width() / 24.0
        pen = QPen(self.color, 1.5)
        pen.setCapStyle(Qt.RoundCap)
        p.setPen(pen)
        p.drawEllipse(QPointF(11 * s, 11 * s), 8 * s, 8 * s)
        p.drawLine(QPointF(21 * s, 21 * s), QPointF(16.65 * s, 16.65 * s))


# ── SearchBar ────────────────────────────────────────────────────


class SearchBar(QFrame):
    """56px floating bar: icon, query, key cap. No buttons inside."""

    def __init__(self, hotkey_label: str = "", parent=None):
        super().__init__(parent)
        self.setObjectName("SearchBar")
        self.setFixedHeight(56)
        self.hotkey_label = hotkey_label

        lay = QHBoxLayout(self)
        lay.setContentsMargins(theme.SPACE["space-4"], 0, theme.SPACE["space-4"], 0)
        lay.setSpacing(theme.SPACE["space-3"])

        self.icon = SearchIcon(20)
        self.input = QLineEdit()
        self.input.setObjectName("Query")
        self.input.setFont(theme.font("search-input"))
        self.input.setPlaceholderText("Describe the file you're looking for")
        self.input.setFrame(False)

        self.kbd = QLabel()
        self.kbd.setObjectName("Kbd")
        self.kbd.setFont(theme.font("badge"))

        lay.addWidget(self.icon, 0, Qt.AlignVCenter)
        lay.addWidget(self.input, 1)
        lay.addWidget(self.kbd, 0, Qt.AlignVCenter)

        self.input.textChanged.connect(self._update_kbd)
        self.input.installEventFilter(self)
        self._update_kbd("")

    def _update_kbd(self, text):
        label = "Esc" if text else self.hotkey_label
        self.kbd.setText(label)
        self.kbd.setVisible(bool(label))

    def eventFilter(self, obj, ev):
        if obj is self.input and ev.type() in (ev.Type.FocusIn, ev.Type.FocusOut):
            self.setProperty("focused", ev.type() == ev.Type.FocusIn)
            self.style().unpolish(self)
            self.style().polish(self)
        return super().eventFilter(obj, ev)


# ── ResultRow ────────────────────────────────────────────────────


class ResultRow(QFrame):
    """Badge, name, highlighted snippet, folder, why it matched, date."""

    clicked = Signal(int)
    activated = Signal(int)

    def __init__(self, idx: int, res: dict, terms, colors: dict, parent=None):
        super().__init__(parent)
        self.idx = idx
        self.setObjectName("ResultRow")
        self.setAttribute(Qt.WA_Hover)
        self.setAttribute(Qt.WA_StyledBackground)
        self.setCursor(Qt.PointingHandCursor)
        self.setProperty("selected", False)

        meta = res.get("metadata") or {}
        filename = res.get("filename", "Unknown")

        grid = QHBoxLayout(self)
        grid.setContentsMargins(12, 10, 12, 10)
        grid.setSpacing(theme.SPACE["space-3"])

        badge = QLabel(badge_label(filename))
        badge.setObjectName("FileBadge")
        badge.setFont(theme.font("badge"))
        badge.setFixedSize(36, 36)
        badge.setAlignment(Qt.AlignCenter)
        grid.addWidget(badge, 0, Qt.AlignTop)

        col = QVBoxLayout()
        col.setSpacing(2)
        title = ElidedLabel(filename, Qt.ElideRight)
        title.setFont(theme.font("result-title"))
        col.addWidget(title)

        snippet = QLabel()
        snippet.setFont(theme.font("snippet"))
        snippet.setProperty("muted", True)
        snippet.setTextFormat(Qt.RichText)
        snippet.setWordWrap(True)
        snippet.setMaximumHeight(QFontMetrics(snippet.font()).lineSpacing() * 2 + 4)
        snippet.setText(highlight_html(soft_wrap(make_snippet(chunk_text(res), terms)),
                                       terms, colors))
        snippet.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)  # never widen the row
        snippet.setAttribute(Qt.WA_TransparentForMouseEvents)
        col.addWidget(snippet)

        meta_row = QHBoxLayout()
        meta_row.setSpacing(theme.SPACE["space-2"])
        path = ElidedLabel(display_folder(res.get("file_path", "")), Qt.ElideMiddle)
        path.setFont(theme.font("path"))
        path.setProperty("muted", True)
        why = QLabel(res.get("reason", "Matched by meaning"))
        why.setObjectName("Why")
        why.setFont(theme.font("label"))
        meta_row.addWidget(path, 1)
        meta_row.addWidget(why, 0)
        col.addLayout(meta_row)
        grid.addLayout(col, 1)

        date = text_label(short_date(meta.get("modified")), "meta", muted=True)
        date.setContentsMargins(0, 3, 0, 0)
        grid.addWidget(date, 0, Qt.AlignTop)

    def set_selected(self, on: bool):
        if self.property("selected") != on:
            self.setProperty("selected", on)
            repolish(self)

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton:
            self.clicked.emit(self.idx)

    def mouseDoubleClickEvent(self, e):
        if e.button() == Qt.LeftButton:
            self.activated.emit(self.idx)


# ── FilterChips ──────────────────────────────────────────────────


class FilterChip(QPushButton):
    """28px pill: label in ink, count in mono ink-muted."""

    def __init__(self, key: str, label: str, parent=None):
        super().__init__(parent)
        self.key = key
        self.setObjectName("Chip")
        self.setCheckable(True)
        self.setCursor(Qt.PointingHandCursor)
        self.setFocusPolicy(Qt.TabFocus)
        self.setProperty("on", False)
        self.setFixedHeight(28)

        lay = QHBoxLayout(self)
        lay.setContentsMargins(12, 0, 12, 0)
        lay.setSpacing(6)
        self.text_lbl = QLabel(label)
        self.text_lbl.setObjectName("ChipText")
        self.text_lbl.setFont(theme.font("chip"))
        self.count_lbl = QLabel("0")
        self.count_lbl.setObjectName("ChipCount")
        self.count_lbl.setFont(theme.font("badge"))
        for w in (self.text_lbl, self.count_lbl):
            w.setAttribute(Qt.WA_TransparentForMouseEvents)
            lay.addWidget(w)
        self.toggled.connect(self._on_toggled)
        self._fit()

    def set_count(self, n: int):
        self.count_lbl.setText(str(n))
        self._fit()

    def _on_toggled(self, on):
        self.setProperty("on", on)
        self.text_lbl.setFont(theme.font("chip-on" if on else "chip"))
        self._fit()
        repolish(self)

    def _fit(self):
        self.setFixedWidth(self.layout().sizeHint().width())


class FilterChips(QWidget):
    """One type chip and one date chip may be selected at a time."""

    changed = Signal()

    TYPES = [("pdf", "PDF"), ("doc", "Word")]
    DATES = [("week", "This week"), ("month", "This month"), ("year", "This year"),
             ("older", "Older")]

    def __init__(self, parent=None):
        super().__init__(parent)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(theme.SPACE["space-2"])
        self.chips = {}
        for group, items in (("type", self.TYPES), ("date", self.DATES)):
            for key, label in items:
                chip = FilterChip(key, label)
                chip.clicked.connect(lambda _=False, g=group, c=chip: self._clicked(g, c))
                self.chips[(group, key)] = chip
                lay.addWidget(chip)
        lay.addStretch(1)
        self.selected = {"type": None, "date": None}

    def _clicked(self, group, chip):
        prev = self.selected[group]
        if prev and prev != chip.key:
            self.chips[(group, prev)].setChecked(False)
        self.selected[group] = chip.key if chip.isChecked() else None
        self.changed.emit()

    def reset(self):
        for chip in self.chips.values():
            chip.setChecked(False)
        self.selected = {"type": None, "date": None}

    @staticmethod
    def type_key(res) -> str:
        ext = os.path.splitext(res.get("filename", ""))[1].lower()
        return "pdf" if ext == ".pdf" else "doc" if ext in (".doc", ".docx") else "other"

    @staticmethod
    def date_key(res) -> str:
        try:
            age = (datetime.datetime.now().timestamp()
                   - float((res.get("metadata") or {}).get("modified"))) / 86400
        except (TypeError, ValueError):
            return "older"
        return "week" if age < 7 else "month" if age < 31 else "year" if age < 365 else "older"

    def keep(self, res) -> bool:
        t, d = self.selected["type"], self.selected["date"]
        return (not t or self.type_key(res) == t) and (not d or self.date_key(res) == d)

    def update_counts(self, results):
        """Counts reflect the other group's filter; zero-count chips hide."""
        for (group, key), chip in self.chips.items():
            other = "date" if group == "type" else "type"
            sel = self.selected[other]
            fn_other = self.date_key if other == "date" else self.type_key
            fn_self = self.type_key if group == "type" else self.date_key
            n = sum(1 for r in results
                    if fn_self(r) == key and (not sel or fn_other(r) == sel))
            chip.set_count(n)
            chip.setVisible(n > 0 or chip.isChecked())


# ── IndexStatus ──────────────────────────────────────────────────


class StatusPill(QFrame):
    """Dot plus a plain sentence. The words carry the state; the dot repeats it."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("Pill")
        self.setFixedHeight(28)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(10, 0, 12, 0)
        lay.setSpacing(theme.SPACE["space-2"])
        self.dot = QLabel()
        self.dot.setFixedSize(8, 8)
        self.text = text_label("", "meta")
        lay.addWidget(self.dot)
        lay.addWidget(self.text)
        self._state = "accent"
        self._colors = {}

    def set_colors(self, colors):
        self._colors = colors
        self._paint_dot()

    def set_state(self, state: str, text: str):
        """state: success | accent | warning | danger"""
        self._state = state
        self.text.setText(text)
        self._paint_dot()

    def _paint_dot(self):
        col = self._colors.get(self._state, "#888")
        self.dot.setStyleSheet(f"background:{col}; border-radius:4px;")


def progress_bar() -> QProgressBar:
    bar = QProgressBar()
    bar.setObjectName("Progress")
    bar.setTextVisible(False)
    bar.setFixedSize(120, 4)
    bar.setRange(0, 1000)
    return bar


# ── EmptyState ───────────────────────────────────────────────────


class EmptyState(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        lay = QVBoxLayout(self)
        pad = theme.SPACE["space-6"]
        lay.setContentsMargins(pad, pad, pad, pad)
        lay.setSpacing(theme.SPACE["space-2"])
        lay.addStretch(1)
        self.title = text_label("", "result-title")
        self.title.setAlignment(Qt.AlignHCenter)
        self.body = text_label("", "body", muted=True, wrap=True)
        self.body.setAlignment(Qt.AlignHCenter)
        lay.addWidget(self.title)
        lay.addWidget(self.body)
        lay.addStretch(1)

    def show_message(self, title, body):
        self.title.setText(title)
        self.body.setText(body)
        # word-wrapped labels need an explicit height or Qt clips the 2nd line
        self.body.setFixedHeight(self.body.heightForWidth(self.BODY_W))

    BODY_W = 460

    def resizeEvent(self, e):
        super().resizeEvent(e)
        side = max(0, (self.width() - self.BODY_W) // 2)
        self.layout().setContentsMargins(side, 0, side, 0)


# ── PreviewPane ──────────────────────────────────────────────────


class PreviewPane(QFrame):
    """The part of the file that matched, with Open / Show in folder / Copy path."""

    open_clicked = Signal()
    folder_clicked = Signal()
    copy_clicked = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("Preview")
        outer = QVBoxLayout(self)
        outer.setContentsMargins(1, 1, 1, 1)
        outer.setSpacing(0)

        head = QFrame()
        head.setObjectName("PreviewHead")
        hl = QVBoxLayout(head)
        hl.setContentsMargins(16, 16, 16, 14)
        hl.setSpacing(4)
        self.title = ElidedLabel("", Qt.ElideRight)
        self.title.setFont(theme.font("heading"))
        self.path = ElidedLabel("", Qt.ElideMiddle)
        self.path.setFont(theme.font("path"))
        self.path.setProperty("muted", True)
        hl.addWidget(self.title)
        hl.addWidget(self.path)
        outer.addWidget(head)

        body = QWidget()
        bl = QVBoxLayout(body)
        bl.setContentsMargins(16, 16, 16, 16)
        bl.setSpacing(theme.SPACE["space-3"])
        self.where = QLabel()
        self.where.setFont(theme.font("badge"))
        self.where.setProperty("muted", True)
        self.passage = QLabel()
        self.passage.setFont(theme.font("body"))
        self.passage.setWordWrap(True)
        self.passage.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.passage.setTextFormat(Qt.RichText)
        self.passage.setAlignment(Qt.AlignTop | Qt.AlignLeft)
        self.passage.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.facts = text_label("", "meta", muted=True)
        bl.addWidget(self.where)
        bl.addWidget(self.passage)
        bl.addWidget(self.facts)
        bl.addStretch(1)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        scroll.setWidget(body)
        outer.addWidget(scroll, 1)
        self.scroll = scroll

        foot = QFrame()
        foot.setObjectName("PreviewFoot")
        fl = QHBoxLayout(foot)
        fl.setContentsMargins(12, 10, 12, 10)
        fl.setSpacing(theme.SPACE["space-2"])
        self.open_btn = Button("Open", "primary")
        self.folder_btn = Button("Show in folder", "secondary")
        self.copy_btn = Button("Copy path", "ghost")
        self.open_btn.clicked.connect(self.open_clicked)
        self.folder_btn.clicked.connect(self.folder_clicked)
        self.copy_btn.clicked.connect(self.copy_clicked)
        fl.addWidget(self.open_btn)
        fl.addWidget(self.folder_btn)
        fl.addStretch(1)
        fl.addWidget(self.copy_btn)
        outer.addWidget(foot)

    def show_result(self, res: dict, terms, colors: dict):
        meta = res.get("metadata") or {}
        self.title.setFullText(res.get("filename", ""))
        self.path.setFullText(display_folder(res.get("file_path", "")))
        part = meta.get("chunk_index")
        self.where.setText(f"PASSAGE {int(part) + 1}" if part is not None else "PASSAGE")
        self.passage.setText(highlight_html(soft_wrap(chunk_text(res)), terms, colors))
        facts = [badge_label(res.get("filename", "")), short_size(meta.get("size")),
                 short_date(meta.get("modified"))]
        self.facts.setText(" · ".join(f for f in facts if f))
        self.copy_btn.setText("Copy path")
        self.scroll.verticalScrollBar().setValue(0)
