"""
ODF Configuration Manager
Handles loading, saving, validation, and migration of config.json
"""

import json
import os
import threading
from pathlib import Path
from typing import Any, Dict, Optional
from copy import deepcopy


DEFAULT_CONFIG = {
    "version": 2,
    "terms_accepted": {"version": "1.0", "date": ""},
    "data_dir": "",
    "model_cache_dir": "",
    "index_dir": "",
    "log_dir": "",
    "update_check": {"enabled": False, "frequency_days": 7, "last_check": None},
    "crash_reporting": {"enabled": False, "method": "mailto"},
    "hotkey": "ctrl+k",
    "theme": "darkly",
    "auto_index_on_start": False,
    "watcher_enabled": True,
    "watcher_debounce_seconds": 5,
}


class ConfigManager:
    _instance = None
    _lock = threading.Lock()

    def __new__(cls, config_path: Optional[str] = None):
        if cls._instance is None:
            with cls._lock:
                if cls._instance is None:
                    cls._instance = super().__new__(cls)
                    cls._instance._initialized = False
        return cls._instance

    def __init__(self, config_path: Optional[str] = None):
        if self._initialized:
            return
        self._config_path = Path(config_path) if config_path else None
        self._config = deepcopy(DEFAULT_CONFIG)
        self._initialized = True

    def set_config_path(self, config_path: str):
        self._config_path = Path(config_path)

    @property
    def config_path(self) -> Path:
        if self._config_path is None:
            raise RuntimeError("Config path not set. Call set_config_path() first.")
        return self._config_path

    def load(self) -> Dict[str, Any]:
        if self.config_path.exists():
            try:
                with open(self.config_path, "r", encoding="utf-8") as f:
                    loaded = json.load(f)
                self._config = self._migrate_and_merge(loaded)
            except (json.JSONDecodeError, OSError) as e:
                print(f"Warning: Failed to load config: {e}. Using defaults.")
        else:
            self._config = deepcopy(DEFAULT_CONFIG)
        return self._config

    def save(self):
        self.config_path.parent.mkdir(parents=True, exist_ok=True)
        tmp_path = self.config_path.with_suffix(".tmp")
        try:
            with open(tmp_path, "w", encoding="utf-8") as f:
                json.dump(self._config, f, indent=2, ensure_ascii=False)
            tmp_path.replace(self.config_path)
        except OSError as e:
            print(f"Error saving config: {e}")
            if tmp_path.exists():
                tmp_path.unlink(missing_ok=True)

    def get(self, key: str, default: Any = None) -> Any:
        keys = key.split(".")
        value = self._config
        for k in keys:
            if isinstance(value, dict) and k in value:
                value = value[k]
            else:
                return default
        return value

    def set(self, key: str, value: Any):
        keys = key.split(".")
        target = self._config
        for k in keys[:-1]:
            if k not in target:
                target[k] = {}
            target = target[k]
        target[keys[-1]] = value

    def update(self, updates: Dict[str, Any]):
        def deep_merge(base: dict, override: dict):
            for k, v in override.items():
                if k in base and isinstance(base[k], dict) and isinstance(v, dict):
                    deep_merge(base[k], v)
                else:
                    base[k] = v
        deep_merge(self._config, updates)

    def _migrate_and_merge(self, loaded: Dict[str, Any]) -> Dict[str, Any]:
        base = deepcopy(DEFAULT_CONFIG)
        version = loaded.get("version", 1)

        if version == 1:
            loaded = self._migrate_v1_to_v2(loaded)

        def deep_merge(base: dict, override: dict):
            for k, v in override.items():
                if k in base and isinstance(base[k], dict) and isinstance(v, dict):
                    deep_merge(base[k], v)
                else:
                    base[k] = v

        deep_merge(base, loaded)
        base["version"] = DEFAULT_CONFIG["version"]
        return base

    def _migrate_v1_to_v2(self, config: Dict[str, Any]) -> Dict[str, Any]:
        return config

    def reset_to_defaults(self):
        self._config = deepcopy(DEFAULT_CONFIG)

    def to_dict(self) -> Dict[str, Any]:
        return deepcopy(self._config)


config = ConfigManager()
