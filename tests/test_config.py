"""Tests for config loading/saving."""

from __future__ import annotations

import json

from bingwall import config as cfgmod
from bingwall.config import Config


def test_default_has_download_dir(tmp_home):
    cfg = Config.default()
    assert cfg.download_dir
    assert cfg.market == "en-US"
    assert cfg.resolution == "UHD"


def test_save_and_load_round_trip(tmp_home):
    cfg = Config.default()
    cfg.download_dir = str(tmp_home / "wallpapers")
    cfg.market = "en-GB"
    cfg.schedule_time = "07:30"
    cfg.save_metadata = False

    cfgmod.save(cfg)
    loaded = cfgmod.load()

    assert loaded is not None
    assert loaded.download_dir == cfg.download_dir
    assert loaded.market == "en-GB"
    assert loaded.schedule_time == "07:30"
    assert loaded.save_metadata is False


def test_load_returns_none_when_missing(tmp_home):
    assert cfgmod.load() is None
    assert not cfgmod.exists()


def test_unknown_keys_ignored(tmp_home):
    p = cfgmod.config_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(
        json.dumps(
            {
                "version": 1,
                "download_dir": str(tmp_home / "x"),
                "unknown_field": "ignore me",
            }
        ),
        encoding="utf-8",
    )
    loaded = cfgmod.load()
    assert loaded is not None
    assert loaded.download_dir == str(tmp_home / "x")


def test_load_or_default_returns_default(tmp_home):
    cfg = cfgmod.load_or_default()
    assert cfg.market == "en-US"
