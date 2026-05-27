"""Config load/save for bingwall."""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Optional

from bingwall import paths

CONFIG_VERSION = 1


@dataclass
class Config:
    version: int = CONFIG_VERSION
    download_dir: str = ""
    market: str = "en-US"
    resolution: str = "UHD"
    save_metadata: bool = True
    skip_if_exists: bool = True
    schedule_time: str = "09:00"  # 24h HH:MM, local time

    @classmethod
    def default(cls) -> "Config":
        return cls(download_dir=str(paths.default_download_dir()))

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict) -> "Config":
        # Tolerate unknown keys & missing keys (forward/backward compat).
        defaults = cls.default().to_dict()
        merged = {**defaults, **{k: v for k, v in data.items() if k in defaults}}
        merged["version"] = CONFIG_VERSION
        return cls(**merged)


def config_path() -> Path:
    return paths.config_file()


def exists() -> bool:
    return config_path().exists()


def load() -> Optional[Config]:
    p = config_path()
    if not p.exists():
        return None
    try:
        with p.open("r", encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, json.JSONDecodeError):
        return None
    return Config.from_dict(data)


def save(cfg: Config) -> Path:
    p = config_path()
    paths.ensure_dir(p.parent)
    tmp = p.with_suffix(p.suffix + ".tmp")
    with tmp.open("w", encoding="utf-8") as f:
        json.dump(cfg.to_dict(), f, indent=2)
    import os

    os.replace(tmp, p)
    return p


def load_or_default() -> Config:
    return load() or Config.default()
