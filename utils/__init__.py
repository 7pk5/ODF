"""
ODF Utilities Package
"""

from .config import config, ConfigManager
from .paths import paths, PathResolver
from .updater import UpdateChecker
from .crash_reporter import CrashReporter, install_crash_reporter
from .open_file import open_file, open_folder, get_file_info

__all__ = [
    "config", "ConfigManager",
    "paths", "PathResolver",
    "UpdateChecker",
    "CrashReporter", "install_crash_reporter",
    "open_file", "open_folder", "get_file_info",
]
