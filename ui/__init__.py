"""
ODF UI Package
"""

from .theme import setup_theme, get_colors, get_font_family, get_font_sizes, DEFAULT_THEME, AVAILABLE_THEMES
from .components import (
    SearchBar, ResultRow, ResultList, DetailPanel, Footer, AnimatedWindowMixin
)
from .search_window import SearchWindow
from .settings_dialog import SettingsDialog
from .wizard import WizardDialog
from .update_banner import UpdateBanner, UpdateChecker
from .crash_dialog import CrashDialog

__all__ = [
    "setup_theme", "get_colors", "get_font_family", "get_font_sizes", "DEFAULT_THEME", "AVAILABLE_THEMES",
    "SearchBar", "ResultRow", "ResultList", "DetailPanel", "Footer", "AnimatedWindowMixin",
    "SearchWindow",
    "SettingsDialog",
    "WizardDialog",
    "UpdateBanner", "UpdateChecker",
    "CrashDialog",
]
