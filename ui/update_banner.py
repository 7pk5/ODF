"""
ODF Update Banner
Slide-down notification banner for available updates.
"""

import tkinter as tk
import ttkbootstrap as ttk
from ttkbootstrap.constants import *
from typing import Optional, Callable
import webbrowser


class UpdateBanner(ttk.Frame):
    def __init__(
        self,
        parent,
        version: str,
        release_url: str,
        changelog: str = "",
        on_dismiss: Optional[Callable] = None,
        *args,
        **kwargs
    ):
        super().__init__(parent, *args, **kwargs)
        self.version = version
        self.release_url = release_url
        self.changelog = changelog
        self.on_dismiss = on_dismiss
        self._visible = False

        self.configure(style="warning.TFrame", padding=(15, 10))

        # Content
        content = ttk.Frame(self)
        content.pack(fill=X)

        # Icon + text
        ttk.Label(content, text="🔄", font=("", 16)).pack(side=LEFT, padx=(0, 10))

        text_frame = ttk.Frame(content)
        text_frame.pack(side=LEFT, fill=X, expand=True)

        ttk.Label(text_frame, text="Update Available", font=("", 11, "bold")).pack(anchor=W)
        ttk.Label(text_frame, text=f"Version {version} is ready to download",
                  font=("", 9), foreground="gray").pack(anchor=W)

        # Buttons
        btn_frame = ttk.Frame(content)
        btn_frame.pack(side=RIGHT, padx=(10, 0))

        ttk.Button(btn_frame, text="View Changelog", command=self._view_changelog).pack(side=LEFT, padx=2)
        ttk.Button(btn_frame, text="Download", style="primary.TButton", command=self._download).pack(side=LEFT, padx=2)
        ttk.Button(btn_frame, text="Later", command=self.hide).pack(side=LEFT, padx=2)

    def _view_changelog(self):
        if self.changelog:
            # Show in a dialog
            pass
        webbrowser.open(self.release_url)

    def _download(self):
        webbrowser.open(self.release_url)

    def show(self):
        if not self._visible:
            self.pack(fill=X, before=self.master.winfo_children()[0] if self.master.winfo_children() else None)
            self._visible = True
            # Auto-hide after 30 seconds
            self.after(30000, self.hide)

    def hide(self):
        if self._visible:
            self.pack_forget()
            self._visible = False
            if self.on_dismiss:
                self.on_dismiss()


class UpdateChecker:
    """Checks GitHub Releases for updates."""

    GITHUB_API = "https://api.github.com/repos/{owner}/{repo}/releases/latest"

    def __init__(self, owner: str, repo: str, current_version: str):
        self.owner = owner
        self.repo = repo
        self.current_version = current_version

    def check_now(self, callback: Optional[Callable] = None):
        """Check for updates asynchronously."""
        import threading
        threading.Thread(target=self._check_thread, args=(callback,), daemon=True).start()

    def _check_thread(self, callback):
        try:
            import urllib.request
            import json

            url = self.GITHUB_API.format(owner=self.owner, repo=self.repo)
            req = urllib.request.Request(url, headers={"Accept": "application/vnd.github.v3+json"})

            with urllib.request.urlopen(req, timeout=10) as response:
                data = json.loads(response.read().decode())

            latest_version = data.get("tag_name", "").lstrip("v")
            release_url = data.get("html_url", "")
            changelog = data.get("body", "")

            if self._is_newer(latest_version):
                if callback:
                    callback({
                        "version": latest_version,
                        "release_url": release_url,
                        "changelog": changelog,
                    })
            else:
                if callback:
                    callback(None)

        except Exception:
            if callback:
                callback(None)

    def _is_newer(self, latest: str) -> bool:
        """Compare version strings."""
        try:
            current_parts = [int(x) for x in self.current_version.split(".")]
            latest_parts = [int(x) for x in latest.split(".")]

            # Pad shorter with zeros
            max_len = max(len(current_parts), len(latest_parts))
            current_parts += [0] * (max_len - len(current_parts))
            latest_parts += [0] * (max_len - len(latest_parts))

            return latest_parts > current_parts
        except Exception:
            return False
