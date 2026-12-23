"""
ODF Crash Reporter
Captures unhandled exceptions, shows preview, sends via mailto.
"""

import sys
import traceback
import json
import time
import platform
import threading
import logging
from typing import Optional, Callable, Dict, Any
from pathlib import Path

from utils.config import config
from utils.paths import paths

logger = logging.getLogger(__name__)


class CrashReporter:
    def __init__(self, app_version: str = "1.0.0", support_email: str = "support@odf.example.com"):
        self.app_version = app_version
        self.support_email = support_email
        self._original_excepthook = sys.excepthook
        self._ui_callback: Optional[Callable] = None

    def install(self, ui_callback: Optional[Callable] = None):
        """Install the global exception handler."""
        self._ui_callback = ui_callback
        sys.excepthook = self._handle_exception

    def _handle_exception(self, exc_type, exc_value, exc_traceback):
        """Global exception handler."""
        if issubclass(exc_type, KeyboardInterrupt):
            self._original_excepthook(exc_type, exc_value, exc_traceback)
            return

        logger.exception("Unhandled exception", exc_info=(exc_type, exc_value, exc_traceback))

        # Build crash report
        crash_data = self._build_crash_data(exc_type, exc_value, exc_traceback)

        # Log to file
        self._log_crash(crash_data)

        # Show crash dialog if UI callback available
        if self._ui_callback:
            try:
                self._ui_callback(crash_data)
            except Exception:
                pass  # UI failed, at least we logged it

        # Call original handler (will exit)
        self._original_excepthook(exc_type, exc_value, exc_traceback)

    def _build_crash_data(self, exc_type, exc_value, exc_traceback) -> Dict[str, Any]:
        """Build minimal crash report (no PII)."""
        tb_lines = traceback.format_exception(exc_type, exc_value, exc_traceback)
        tb_str = "".join(tb_lines)

        # Get UI context if available
        ui_context = "unknown"
        try:
            # Could add more context here
            import threading
            ui_context = f"thread:{threading.current_thread().name}"
        except Exception:
            pass

        # Config hash for debugging (no PII)
        config_str = json.dumps(config.to_dict(), sort_keys=True)
        import hashlib
        config_hash = hashlib.sha256(config_str.encode()).hexdigest()[:16]

        return {
            "app": "ODF",
            "version": self.app_version,
            "platform": platform.platform(),
            "python": platform.python_version(),
            "timestamp": time.time(),
            "timestamp_iso": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "exception": f"{exc_type.__name__}: {exc_value}",
            "traceback": tb_str,
            "ui_context": ui_context,
            "config_hash": config_hash,
        }

    def _log_crash(self, crash_data: Dict):
        """Log crash to file."""
        try:
            log_dir = paths.log_dir
            log_dir.mkdir(parents=True, exist_ok=True)
            crash_log = log_dir / "crashes.log"

            with open(crash_log, "a", encoding="utf-8") as f:
                f.write(f"\n{'='*60}\n")
                f.write(f"Crash at {crash_data['timestamp_iso']}\n")
                f.write(f"Version: {crash_data['version']}\n")
                f.write(f"Exception: {crash_data['exception']}\n")
                f.write(f"Traceback:\n{crash_data['traceback']}\n")
        except Exception:
            pass

    def create_mailto_link(self, crash_data: Dict) -> str:
        """Create mailto: link for sending crash report."""
        import urllib.parse

        subject = f"ODF Crash Report - v{crash_data.get('version', 'unknown')}"
        body = json.dumps(crash_data, indent=2)

        import urllib.parse
        mailto_url = f"mailto:{'support@odf.example.com'}?subject={urllib.parse.quote(subject)}&body={urllib.parse.quote(body)}"
        return mailto_url

    def send_report(self, crash_data: Dict) -> bool:
        """Open mailto link in default email client."""
        import webbrowser
        try:
            mailto_url = self.create_mailto_link(crash_data)
            import webbrowser
            webbrowser.open(mailto_url)
            return True
        except Exception:
            return False


def install_crash_reporter(app_version: str = "1.0.0", ui_callback: Optional[Callable] = None) -> CrashReporter:
    """Install crash reporter if enabled in config."""
    if not config.get("crash_reporting.enabled", False):
        return None

    reporter = CrashReporter(app_version)
    reporter.install(ui_callback)
    return reporter
