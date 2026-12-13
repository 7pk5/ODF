# ODF

Offline Document Finder. Press a hotkey, describe the file you remember, open it. Everything stays on this laptop.

This system styles the Windows desktop app, which is built in Python with PySide6 (Qt). Tokens are the source of truth; components show how they combine.

## Content fundamentals

**Voice.** Calm, plain, second person. Sentence case. No exclamation marks, no "AI-powered", no jargon. Say what happened, with a number.

| Moment | Write | Not |
| --- | --- | --- |
| Placeholder | Describe the file you're looking for | Search anything! |
| Results | 12 files | Found 12 amazing results |
| Why it matched | Matched by meaning · by words · by name | Semantic score 0.82 |
| Nothing found | Nothing matches yet. Describe what is inside the file, not its name. | No results. |
| Still indexing | Still reading 41% of your files. Results will improve. | Indexing in progress... |
| Privacy line | Everything stays on this laptop. | Secure and private |
| Drive missing | Drive E: is not connected. Results from it are still searchable. | Error 0x80070015 |

**Dates and sizes.** Short and local: Mar 14, 3 days ago, 2.1 MB. Paths in mono, middle-truncated.

## Visual foundations

- **Mood.** A quiet system utility. Light is the default, dark is a first-class theme, not an inverted copy.
- **Colour.** Warm neutral surfaces (`surface-0`, `surface-1`, `surface-2`), `ink` for text, `ink-muted` for everything secondary. One accent, `accent`, is used only for the selected row, focus, primary actions, progress and the caret. `highlight` appears only behind matched words. No gradients.
- **Type.** Windows system fonts (Segoe UI Variable); no font files ship. Mono (Cascadia Mono) is for file-type badges, key caps and paths. Styles: `search-input` 22, `heading` 18, `result-title` 15, `body` 14, `meta` 12, `label` 12.
- **Spacing.** 4px base: `space-1` to `space-6`. Rows pad `space-3`; panels pad `space-4`.
- **Radius.** `radius-lg` for the floating bar and panels, `radius-md` for rows, buttons and badges, `radius-sm` for key caps, `radius-pill` for chips, status pills, toggles and progress.
- **Elevation.** Only the floating bar casts a shadow (`shadow-float`). Panels and rows use `line` hairlines.
- **Motion.** Fades under 120 ms. Results never jump while the reranker reorders them: the list reorders in place. Honour Windows "reduce motion".
- **Focus.** A 2px `ring` outline with 2px offset, always visible. The app is keyboard-first.
- **Contrast.** Text is at least 4.5:1 in both themes. Control borders use `line-strong`; `line` is decoration only.
- **File types.** Shown by a mono badge (PDF, DOC, XLS, IMG, VID), never by colour alone.

## Iconography

Outline icons, 1.5px stroke, 16 or 20px, drawn in `currentColor` and tinted `ink-muted`. Use the Lucide set (ISC license). No filled icons, no emoji. Icons support a label; they never replace one.

## Using the tokens in the Python app

Load `tokens.json`, pick a theme, resolve aliases (`ring` points to `accent`), then fill a Qt stylesheet template.

```python
import json

tokens = json.load(open("tokens.json", encoding="utf-8"))
theme = "dark"  # or "light"

def resolve(value):
    v = value[theme] if isinstance(value, dict) else value
    return v

colors = {t["name"]: resolve(t["value"]) for t in tokens["color"]["tokens"]}
colors["ring"] = colors["accent"]  # alias

qss = f"""
QLineEdit {{ background: {colors['surface-1']}; color: {colors['ink']};
            border: 1px solid {colors['line']}; border-radius: 16px; font-size: 22px; }}
"""
```

## Components

SearchBar, ResultRow, FileBadge, FilterChips, PreviewPane, IndexStatus, EmptyState, Toggle, Button.
