"""
ODF Path Resolver
Cross-platform directory resolution using platformdirs (XDG Base Directory Spec on Linux)
"""

import os
from pathlib import Path
from typing import Optional
from platformdirs import PlatformDirs


class PathResolver:
    def __init__(self, config_dir: Optional[str] = None):
        self._dirs = PlatformDirs("ODF", "ODF")
        self._config_dir = Path(config_dir) if config_dir else Path(self._dirs.user_config_dir)
        self._data_dir: Optional[Path] = None
        self._cache_dir: Optional[Path] = None
        self._log_dir: Optional[Path] = None
        self._model_cache_dir: Optional[Path] = None
        self._index_dir: Optional[Path] = None

    @property
    def config_dir(self) -> Path:
        return self._config_dir

    @property
    def data_dir(self) -> Path:
        if self._data_dir is None:
            self._data_dir = Path(self._dirs.user_data_dir)
        return self._data_dir

    @property
    def cache_dir(self) -> Path:
        if self._cache_dir is None:
            self._cache_dir = Path(self._dirs.user_cache_dir)
        return self._cache_dir

    @property
    def log_dir(self) -> Path:
        if self._log_dir is None:
            self._log_dir = self.data_dir / "logs"
        return self._log_dir

    @property
    def model_cache_dir(self) -> Path:
        if self._model_cache_dir is None:
            self._model_cache_dir = self.cache_dir / "models"
        return self._model_cache_dir

    @property
    def index_dir(self) -> Path:
        if self._index_dir is None:
            self._index_dir = self.data_dir / "index"
        return self._index_dir

    @property
    def manifest_db(self) -> Path:
        return self.data_dir / "file_manifest.db"

    @property
    def folder_registry_db(self) -> Path:
        return self.data_dir / "folder_registry.db"

    def ensure_all_dirs(self):
        for path in [
            self.config_dir,
            self.data_dir,
            self.cache_dir,
            self.log_dir,
            self.model_cache_dir,
            self.index_dir,
        ]:
            path.mkdir(parents=True, exist_ok=True)

    def update_from_config(self, config):
        if config.get("data_dir"):
            self._data_dir = Path(config["data_dir"]).expanduser()
        if config.get("model_cache_dir"):
            self._model_cache_dir = Path(config["model_cache_dir"]).expanduser()
        if config.get("index_dir"):
            self._index_dir = Path(config["index_dir"]).expanduser()
        if config.get("log_dir"):
            self._log_dir = Path(config["log_dir"]).expanduser()

    @staticmethod
    def get_legacy_paths() -> dict:
        import sys
        if getattr(sys, 'frozen', False):
            base = Path(os.environ.get('APPDATA', Path.home())) / 'ODF'
        else:
            base = Path(__file__).parent.parent
        return {
            "base": base,
            "data": base / "data",
            "models": base / "models",
            "chroma_db": base / "data" / "chroma_db",
        }

    def migrate_legacy(self, legacy_paths: dict):
        legacy_db = legacy_paths["data"] / "chroma_db"
        if legacy_db.exists() and not self.index_dir.exists():
            import shutil
            self.index_dir.parent.mkdir(parents=True, exist_ok=True)
            shutil.copytree(legacy_db, self.index_dir, dirs_exist_ok=True)


paths = PathResolver()
