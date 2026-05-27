"""Cross-platform path resolution for config, logs, and data."""

from __future__ import annotations

import os
import platform
from pathlib import Path

APP_NAME = "bingwall"


def _home() -> Path:
    return Path.home()


def config_dir() -> Path:
    """Return the per-user config directory for this OS."""
    system = platform.system()
    if system == "Windows":
        base = os.environ.get("APPDATA")
        if base:
            return Path(base) / APP_NAME
        return _home() / "AppData" / "Roaming" / APP_NAME
    if system == "Darwin":
        return _home() / "Library" / "Application Support" / APP_NAME
    # Linux / *BSD
    base = os.environ.get("XDG_CONFIG_HOME")
    if base:
        return Path(base) / APP_NAME
    return _home() / ".config" / APP_NAME


def log_dir() -> Path:
    """Return the per-user log directory for this OS."""
    system = platform.system()
    if system == "Windows":
        base = os.environ.get("LOCALAPPDATA")
        if base:
            return Path(base) / APP_NAME
        return _home() / "AppData" / "Local" / APP_NAME
    if system == "Darwin":
        return _home() / "Library" / "Logs" / APP_NAME
    base = os.environ.get("XDG_STATE_HOME")
    if base:
        return Path(base) / APP_NAME
    return _home() / ".local" / "state" / APP_NAME


def config_file() -> Path:
    return config_dir() / "config.json"


def log_file() -> Path:
    return log_dir() / "bingwall.log"


def default_download_dir() -> Path:
    """Sensible default folder for the daily images."""
    return _home() / "Pictures" / "BingDaily"


def ensure_dir(p: Path) -> Path:
    p.mkdir(parents=True, exist_ok=True)
    return p
