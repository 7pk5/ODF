"""
ODF design system → Qt.

tokens.json (ui/design/) is the source of truth. This module loads it, resolves
one theme (light/dark), and produces:
  * colors(theme)      → {token-name: "#hex"}
  * font(style)        → QFont for a named type style (search-input, body, badge, ...)
  * stylesheet(theme)  → the application QSS
  * palette(theme)     → a QPalette so native dialogs match the theme
"""

import json
import os
import sys

from PySide6.QtGui import QColor, QFont, QPalette

# ── Token loading ────────────────────────────────────────────────


def _design_dir() -> str:
    # PyInstaller unpacks bundled data under sys._MEIPASS
    base = getattr(sys, "_MEIPASS", os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    return os.path.join(base, "ui", "design")


with open(os.path.join(_design_dir(), "tokens.json"), encoding="utf-8") as _f:
    TOKENS = json.load(_f)

# Font families. Segoe/Cascadia on Windows (as the system specifies); the rest
# are fallbacks so the same design reads well on macOS and Linux.
SANS = ["Segoe UI Variable Text", "Segoe UI", "SF Pro Text", "Inter",
        "Cantarell", "Noto Sans", "DejaVu Sans"]
MONO = ["Cascadia Mono", "Consolas", "SF Mono", "JetBrains Mono",
        "Noto Sans Mono", "DejaVu Sans Mono"]


def _px(v) -> int:
    return int(str(v).replace("px", ""))


SPACE = {t["name"]: _px(t["value"]) for t in TOKENS["spacing"]["tokens"]}
RADIUS = {t["name"]: min(_px(t["value"]), 999) for t in TOKENS["radius"]["tokens"]}

# Type styles keyed by name → (family list, px size, weight, letter-spacing em)
_TYPE = {}
for _group in TOKENS["type"]["groups"]:
    fam = MONO if _group["family"] == "mono" else SANS
    for s in _group["styles"]:
        ls = s.get("letterSpacing", "0em").replace("em", "")
        _TYPE[s["name"]] = (fam, _px(s["fontSize"]), s["fontWeight"], float(ls))

# Component-level styles the system defines in its component specs
_TYPE.setdefault("button", (SANS, 13, 600, 0.0))     # Button: semibold 13px
_TYPE.setdefault("snippet", (SANS, 13, 400, 0.0))    # ResultRow snippet: 13px
_TYPE.setdefault("chip", (SANS, 13, 400, 0.0))       # FilterChips label: 13px
_TYPE.setdefault("chip-on", (SANS, 13, 600, 0.0))


def font(style: str) -> QFont:
    fam, size, weight, ls = _TYPE[style]
    f = QFont()
    f.setFamilies(fam)
    f.setPixelSize(size)
    f.setWeight(QFont.Weight(weight))
    if ls:
        f.setLetterSpacing(QFont.PercentageSpacing, 100 + ls * 100)
    if fam is MONO:
        f.setStyleHint(QFont.Monospace)
    return f


# ── Colours ──────────────────────────────────────────────────────


def colors(theme: str) -> dict:
    out = {}
    for t in TOKENS["color"]["tokens"]:
        v = t["value"]
        out[t["name"]] = v[theme] if isinstance(v, dict) else v
    # resolve aliases such as "{accent}"
    for k, v in out.items():
        if isinstance(v, str) and v.startswith("{"):
            out[k] = out[v.strip("{}")]
    return out


def shadow(theme: str):
    """shadow-float as (blur, y-offset, QColor) — Qt supports one shadow layer,
    so the larger, softer layer of the token is used."""
    if theme == "dark":
        return 48, 16, QColor(0, 0, 0, int(0.55 * 255))
    return 40, 12, QColor(20, 18, 12, int(0.18 * 255))


def palette(theme: str) -> QPalette:
    c = colors(theme)
    p = QPalette()
    roles = {
        QPalette.Window: "surface-1", QPalette.WindowText: "ink",
        QPalette.Base: "surface-1", QPalette.AlternateBase: "surface-2",
        QPalette.Text: "ink", QPalette.Button: "surface-2",
        QPalette.ButtonText: "ink", QPalette.Highlight: "accent",
        QPalette.HighlightedText: "on-accent", QPalette.PlaceholderText: "ink-muted",
        QPalette.ToolTipBase: "surface-1", QPalette.ToolTipText: "ink",
        QPalette.Link: "accent",
    }
    for role, tok in roles.items():
        p.setColor(role, QColor(c[tok]))
    return p


# ── Stylesheet ───────────────────────────────────────────────────


def stylesheet(theme: str) -> str:
    c = colors(theme)
    r_sm, r_md, r_lg = RADIUS["radius-sm"], RADIUS["radius-md"], RADIUS["radius-lg"]
    return f"""
    QWidget#Root {{ background: transparent; }}

    QLabel {{ color: {c['ink']}; background: transparent; }}
    QLabel[muted="true"] {{ color: {c['ink-muted']}; }}
    QLabel#Why {{ color: {c['accent']}; }}

    QToolTip {{ background: {c['surface-1']}; color: {c['ink']};
               border: 1px solid {c['line']}; padding: 4px 6px; }}

    /* SearchBar — the only element with shadow-float */
    QFrame#SearchBar {{ background: {c['surface-1']}; border: 1px solid {c['line']};
                       border-radius: {r_lg}px; }}
    QFrame#SearchBar[focused="true"] {{ border: 2px solid {c['ring']}; }}
    QLineEdit#Query {{ background: transparent; border: none; color: {c['ink']};
                      selection-background-color: {c['accent-soft']};
                      selection-color: {c['ink']}; padding: 0; }}
    QLabel#Kbd {{ background: {c['surface-2']}; border: 1px solid {c['line']};
                 border-radius: {r_sm}px; color: {c['ink-muted']}; padding: 3px 6px; }}

    /* Panels */
    QFrame#Panel {{ background: {c['surface-1']}; border: 1px solid {c['line']};
                   border-radius: {r_lg}px; }}
    QFrame#Footer {{ background: {c['surface-0']}; border: none;
                    border-top: 1px solid {c['line']};
                    border-bottom-left-radius: {r_lg - 1}px;
                    border-bottom-right-radius: {r_lg - 1}px; }}
    QFrame#Hairline {{ background: {c['line']}; border: none; }}

    /* Result rows */
    QWidget#ResultsHost {{ background: transparent; }}
    QFrame#ResultRow {{ background: transparent; border-radius: {r_md}px; }}
    QFrame#ResultRow:hover {{ background: {c['surface-2']}; }}
    QFrame#ResultRow[selected="true"] {{ background: {c['accent-soft']}; }}

    /* FileBadge */
    QLabel#FileBadge {{ background: {c['surface-2']}; border: 1px solid {c['line']};
                       border-radius: {r_md}px; color: {c['ink-muted']}; }}
    QFrame#ResultRow[selected="true"] QLabel#FileBadge {{ background: {c['surface-1']}; }}

    /* FilterChips */
    QPushButton#Chip {{ background: {c['surface-1']}; border: 1px solid {c['line-strong']};
                       border-radius: 14px; padding: 0; }}
    QPushButton#Chip:hover {{ background: {c['surface-2']}; }}
    QPushButton#Chip[on="true"] {{ background: {c['accent-soft']}; border: 1px solid {c['accent']}; }}
    QPushButton#Chip:focus {{ border: 2px solid {c['ring']}; }}
    QLabel#ChipText {{ color: {c['ink']}; }}
    QLabel#ChipCount {{ color: {c['ink-muted']}; }}
    QPushButton#Chip[on="true"] QLabel#ChipText,
    QPushButton#Chip[on="true"] QLabel#ChipCount {{ color: {c['accent']}; }}

    /* Buttons: primary / secondary / ghost */
    QPushButton[kind] {{ min-height: 32px; max-height: 32px; border-radius: {r_md}px;
                        padding: 0 14px; }}
    QPushButton[kind="primary"] {{ background: {c['accent']}; color: {c['on-accent']};
                                  border: 2px solid {c['accent']}; }}
    QPushButton[kind="secondary"] {{ background: {c['surface-1']}; color: {c['ink']};
                                    border: 1px solid {c['line-strong']}; }}
    QPushButton[kind="secondary"]:hover {{ background: {c['surface-2']}; }}
    QPushButton[kind="ghost"] {{ background: transparent; color: {c['ink-muted']};
                                border: 1px solid transparent; }}
    QPushButton[kind="ghost"]:hover {{ background: {c['surface-2']}; color: {c['ink']}; }}
    QPushButton[kind="primary"]:focus {{ border: 2px solid {c['ink']}; }}
    QPushButton[kind="secondary"]:focus,
    QPushButton[kind="ghost"]:focus {{ border: 2px solid {c['ring']}; }}
    QPushButton[kind]:disabled {{ background: {c['surface-2']}; color: {c['ink-muted']};
                                 border: 1px solid {c['line']}; }}

    /* IndexStatus */
    QFrame#Pill {{ background: {c['surface-2']}; border-radius: 14px; }}
    QProgressBar#Progress {{ background: {c['surface-2']}; border: none; border-radius: 2px; }}
    QProgressBar#Progress::chunk {{ background: {c['accent']}; border-radius: 2px; }}

    /* PreviewPane */
    QFrame#Preview {{ background: {c['surface-1']}; border: 1px solid {c['line']};
                     border-radius: {r_lg}px; }}
    QFrame#PreviewHead {{ background: transparent; border: none;
                         border-bottom: 1px solid {c['line']}; }}
    QFrame#PreviewFoot {{ background: {c['surface-0']}; border: none;
                         border-top: 1px solid {c['line']};
                         border-bottom-left-radius: {r_lg - 1}px;
                         border-bottom-right-radius: {r_lg - 1}px; }}

    /* Scroll areas */
    QScrollArea {{ background: transparent; border: none; }}
    QScrollArea > QWidget > QWidget {{ background: transparent; }}
    QScrollBar:vertical {{ background: transparent; width: 10px; margin: 2px; }}
    QScrollBar::handle:vertical {{ background: {c['line']}; border-radius: 3px; min-height: 28px; }}
    QScrollBar::handle:vertical:hover {{ background: {c['line-strong']}; }}
    QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height: 0; }}
    QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {{ background: none; }}

    QMessageBox {{ background: {c['surface-1']}; }}
    """
