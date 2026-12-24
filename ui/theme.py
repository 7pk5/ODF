"""
ODF UI Theme Configuration
ttkbootstrap theme setup with platform-specific font fallbacks.
"""

import sys
import platform
import ttkbootstrap as ttk
from ttkbootstrap.constants import *

# Theme names
AVAILABLE_THEMES = {
    "darkly": "Dark (Default)",
    "flatly": "Light",
    "superhero": "Dark Blue",
    "cyborg": "Dark Gray",
    "solar": "Solarized Light",
    "morph": "Morph",
    "journal": "Journal",
    "darkly": "Darkly",
    "vapor": "Vapor",
    "simplex": "Simplex",
    "cerulean": "Cerulean",
    "cosmo": "Cosmo",
    "litera": "Literata",
    "lumen": "Lumen",
    "minty": "Minty",
    "pulse": "Pulse",
    "sandstone": "Sandstone",
    "united": "United",
    "yeti": "Yeti",
}

DEFAULT_THEME = "darkly"


def get_font_family() -> str:
    """Get platform-appropriate font family."""
    system = platform.system().lower()
    if system == "windows":
        return "Segoe UI"
    elif system == "darwin":
        return "SF Pro Text"
    else:  # Linux
        # Try common Linux fonts in order
        return "Ubuntu"


def get_font_sizes() -> dict:
    """Get standard font sizes for UI elements."""
    return {
        "title": 20,
        "heading": 13,
        "body": 11,
        "small": 10,
        "tiny": 9,
        "icon": 22,
        "search_icon": 26,
    }


def setup_theme(root: ttk.Window, theme_name: str = DEFAULT_THEME):
    """Apply theme and custom styles to the root window."""
    # Set theme
    root.style.theme_use(theme_name)

    font_family = get_font_family()
    sizes = get_font_sizes()

    # Custom styles
    style = root.winfo_toplevel().style

    # Search bar entry
    style.configure(
        "Search.TEntry",
        font=(font_family, sizes["title"]),
        padding=(4, 8),
        borderwidth=0,
    )

    # Result row
    style.configure(
        "Result.TFrame",
        background=style.colors.bg,
    )
    style.map(
        "Result.TFrame",
        background=[("selected", style.colors.primary)],
    )

    # Detail panel
    style.configure(
        "Detail.TFrame",
        background=style.colors.secondary,
    )

    # Footer
    style.configure(
        "Footer.TFrame",
        background=style.colors.bg,
    )

    # Status label
    style.configure(
        "Status.TLabel",
        font=(font_family, sizes["small"]),
        foreground=style.colors.fg,
    )

    # Progress bar
    style.configure(
        "Search.Horizontal.TProgressbar",
        thickness=3,
    )

    # Buttons
    style.configure(
        "Index.TButton",
        font=(font_family, sizes["small"]),
        padding=(12, 4),
    )

    # Detail labels
    style.configure(
        "DetailTitle.TLabel",
        font=(font_family, sizes["heading"], "bold"),
        foreground=style.colors.fg,
    )
    style.configure(
        "DetailMeta.TLabel",
        font=(font_family, sizes["body"]),
        foreground=style.colors.fg,
    )
    style.configure(
        "DetailMetaKey.TLabel",
        font=(font_family, sizes["body"]),
        foreground=style.colors.secondary,
    )

    # Result row labels
    style.configure(
        "ResultName.TLabel",
        font=(font_family, sizes["heading"], "bold"),
        foreground=style.colors.fg,
    )
    style.configure(
        "ResultPath.TLabel",
        font=(font_family, sizes["small"]),
        foreground=style.colors.secondary,
    )
    style.configure(
        "ResultReason.TLabel",
        font=(font_family, sizes["small"], "bold"),
        foreground=style.colors.info,
        background=style.colors.bg,
    )
    style.configure(
        "ResultSnippet.TLabel",
        font=(font_family, sizes["small"]),
        foreground=style.colors.fg,
        background=style.colors.bg,
    )
    style.configure(
        "ResultScore.TLabel",
        font=(font_family, sizes["small"], "bold"),
        foreground=style.colors.secondary,
    )

    # Selected row labels
    style.configure(
        "SelectedName.TLabel",
        font=(font_family, sizes["heading"], "bold"),
        foreground=style.colors.fg,
    )
    style.configure(
        "SelectedReason.TLabel",
        font=(font_family, sizes["small"], "bold"),
        foreground=style.colors.info,
        background=style.colors.bg,
    )
    style.configure(
        "SelectedSnippet.TLabel",
        font=(font_family, sizes["small"]),
        foreground=style.colors.fg,
        background=style.colors.bg,
    )
    style.configure(
        "SelectedPath.TLabel",
        font=(font_family, sizes["small"]),
        foreground="#d0e8ff",
    )
    style.configure(
        "SelectedScore.TLabel",
        font=(font_family, sizes["small"], "bold"),
        foreground=style.colors.fg,
    )

    return font_family, sizes


def get_colors(root: ttk.Window) -> dict:
    """Get theme colors for custom drawing."""
    style = root.winfo_toplevel().style
    return {
        "bg": style.colors.bg,
        "fg": style.colors.fg,
        "primary": style.colors.primary,
        "secondary": style.colors.secondary,
        "success": style.colors.success,
        "info": style.colors.info,
        "warning": style.colors.warning,
        "danger": style.colors.danger,
        "light": style.colors.light,
        "dark": style.colors.dark,
        "border": style.colors.border,
        "input_bg": style.colors.inputbg,
        "input_fg": style.colors.inputfg,
    }
