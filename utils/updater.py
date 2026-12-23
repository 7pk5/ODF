"""
ODF Update Checker
Checks GitHub Releases for updates (opt-in, cached, privacy-preserving).
"""

import json
import time
import threading
import urllib.request
import urllib.error
from pathlib import Path
from typing import Optional, Callable, Dict, Any
import logging

from utils.config import config
from utils.paths import paths

logger = logging.getLogger(__name__)


class UpdateChecker:
    GITHUB_API = "https://api.github.com/repos/{owner}/{repo}/releases/latest"
    CACHE_FILE = "update_cache.json"

    def __init__(self, owner: str = "your-org", repo: str = "ODF", current_version: str = "1.0.0"):
        self.owner = owner
        self.repo = repo
        self.current_version = current_version
        self.cache_path = paths.cache_dir / self.CACHE_FILE

    def check_now(self, force: bool = False, callback: Optional[Callable] = None):
        """Check for updates asynchronously."""
        if not force and not self._should_check():
            if callback:
                callback(None)
            return

        threading.Thread(target=self._check_thread, args=(callback,), daemon=True).start()

    def _should_check(self) -> bool:
        update_config = config.get("update_check", {})
        if not update_config.get("enabled", False):
            return False

        last_check = update_config.get("last_check")
        if last_check:
            frequency = update_config.get("frequency_days", 7)
            if (time.time() - last_check) < (frequency * 86400):
                return False

        return True

    def _check_thread(self, callback: Optional[Callable]):
        try:
            url = self.GITHUB_API.format(owner=self.owner, repo=self.repo)
            req = urllib.request.Request(
                url,
                headers={"Accept": "application/vnd.github.v3+json", "User-Agent": "ODF-Updater"}
            )

            with urllib.request.urlopen(req, timeout=10) as response:
                data = json.loads(response.read().decode())

            latest_version = data.get("tag_name", "").lstrip("v")
            release_url = data.get("html_url", "")
            changelog = data.get("body", "")
            published_at = data.get("published_at", "")

            # Update last check time
            config.set("update_check.last_check", time.time())
            config.save()

            # Check cache
            cached = self._load_cache()
            if cached and cached.get("version") == latest_version and not cached.get("notified"):
                # Already seen this version
                if callback:
                    callback(None)
                return

            is_newer = self._is_newer(latest_version)

            result = {
                "version": latest_version,
                "release_url": release_url,
                "changelog": changelog,
                "published_at": published_at,
                "is_newer": is_newer,
            }

            # Cache result
            self._save_cache(result)

            if callback:
                callback(result if is_newer else None)

        except urllib.error.HTTPError as e:
            logger.warning(f"Update check failed: HTTP {e.code}")
            if callback:
                callback(None)
        except Exception as e:
            logger.warning(f"Update check failed: {e}")
            if callback:
                callback(None)

    def _is_newer(self, latest: str) -> bool:
        """Compare version strings."""
        try:
            current_parts = [int(x) for x in self.current_version.split(".")]
            latest_parts = [int(x) for x in latest.split(".")]

            max_len = max(len(current_parts), len(latest_parts))
            current_parts += [0] * (max_len - len(current_parts))
            latest_parts += [0] * (max_len - len(latest_parts))

            return latest_parts > current_parts
        except Exception:
            return False

    def _load_cache(self) -> Optional[Dict]:
        try:
            if self.cache_path.exists():
                with open(self.cache_path, "r") as f:
                    return json.load(f)
        except Exception:
            pass
        return None

    def _save_cache(self, data: Dict):
        try:
            self.cache_path.parent.mkdir(parents=True, exist_ok=True)
            with open(self.cache_path, "w") as f:
                json.dump(data, f)
        except Exception:
            pass

    def mark_notified(self, version: str):
        cached = self._load_cache() or {}
        cached["notified"] = True
        cached["version"] = version
        self._save_cache(cached)

    def get_cached_update(self) -> Optional[Dict]:
        """Get cached update info if available and newer."""
        cached = self._load_cache()
        if cached and cached.get("is_newer"):
            return cached
        return None
