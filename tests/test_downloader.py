"""Tests for downloader.py against mocked requests."""

from __future__ import annotations

import datetime as _dt
import json
from pathlib import Path

import pytest

from bingwall import downloader
from bingwall.config import Config
from bingwall.downloader import DownloadError, build_image_urls, download_today


SAMPLE_META = {
    "startdate": "20260525",
    "fullstartdate": "202605260000",
    "enddate": "20260527",
    "url": "/th?id=OHR.SampleImage_EN-US1234567890_1920x1080.jpg&rf=la.jpg",
    "urlbase": "/th?id=OHR.SampleImage_EN-US1234567890",
    "copyright": "Sample copyright (© Photographer)",
    "copyrightlink": "https://example.com",
    "title": "Sample Image",
}


def test_build_image_urls_uhd_first():
    urls = build_image_urls(SAMPLE_META, "UHD")
    assert urls[0].endswith("_UHD.jpg")
    assert any(u.endswith("_1920x1200.jpg") for u in urls)
    assert any(u.endswith("_1920x1080.jpg") for u in urls)
    # Original is the last fallback if it differs.
    assert urls[-1].startswith("https://www.bing.com/")


def test_build_image_urls_explicit_resolution():
    urls = build_image_urls(SAMPLE_META, "1366x768")
    assert urls[0].endswith("_1366x768.jpg")
    # UHD fallbacks still present.
    assert any(u.endswith("_UHD.jpg") for u in urls)


def test_build_image_urls_missing_data_raises():
    with pytest.raises(DownloadError):
        build_image_urls({}, "UHD")


class _FakeResponse:
    def __init__(self, status=200, content=b"", content_type="image/jpeg", json_body=None):
        self.status_code = status
        self.headers = {"Content-Type": content_type}
        self._content = content
        self._json = json_body

    def iter_content(self, chunk_size=64 * 1024):
        for i in range(0, len(self._content), chunk_size):
            yield self._content[i : i + chunk_size]

    def json(self):
        if self._json is None:
            raise ValueError("no json body")
        return self._json

    def close(self):
        pass

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError(f"HTTP {self.status_code}")


def test_download_today_writes_file_and_sidecar(tmp_path, monkeypatch, tmp_home):
    download_dir = tmp_path / "out"
    cfg = Config.default()
    cfg.download_dir = str(download_dir)
    cfg.save_metadata = True

    fake_image = b"\xff\xd8\xff\xe0" + b"X" * 100  # tiny fake JPEG

    api_url_called = {}

    def fake_get(url, *, stream=False):
        if "HPImageArchive" in url:
            return _FakeResponse(json_body={"images": [SAMPLE_META]})
        if url.endswith("_UHD.jpg"):
            api_url_called["url"] = url
            return _FakeResponse(content=fake_image)
        return _FakeResponse(status=404, content_type="text/html")

    monkeypatch.setattr(downloader, "_http_get", fake_get)

    fixed_now = _dt.datetime(2026, 5, 26, 12, 0, 0).astimezone()
    out = download_today(cfg, now=fixed_now)

    assert out.name == "20260526.jpg"
    assert out.exists()
    assert out.read_bytes() == fake_image

    sidecar = download_dir / "20260526.json"
    assert sidecar.exists()
    data = json.loads(sidecar.read_text(encoding="utf-8"))
    assert data["local_date"] == "20260526"
    assert data["image_url"].endswith("_UHD.jpg")
    assert data["bing"]["title"] == "Sample Image"


def test_download_today_falls_back_when_uhd_fails(tmp_path, monkeypatch, tmp_home):
    download_dir = tmp_path / "out"
    cfg = Config.default()
    cfg.download_dir = str(download_dir)
    cfg.save_metadata = False

    fake_image = b"\x00\x01\x02IMG"

    def fake_get(url, *, stream=False):
        if "HPImageArchive" in url:
            return _FakeResponse(json_body={"images": [SAMPLE_META]})
        if url.endswith("_UHD.jpg"):
            return _FakeResponse(status=404, content_type="text/html")
        if url.endswith("_1920x1200.jpg"):
            return _FakeResponse(status=404, content_type="text/html")
        if url.endswith("_1920x1080.jpg"):
            return _FakeResponse(content=fake_image)
        return _FakeResponse(status=404, content_type="text/html")

    monkeypatch.setattr(downloader, "_http_get", fake_get)

    fixed_now = _dt.datetime(2026, 5, 26).astimezone()
    out = download_today(cfg, now=fixed_now)
    assert out.read_bytes() == fake_image


def test_download_today_skips_if_exists(tmp_path, monkeypatch, tmp_home):
    download_dir = tmp_path / "out"
    download_dir.mkdir()
    fixed_now = _dt.datetime(2026, 5, 26).astimezone()
    existing = download_dir / "20260526.jpg"
    existing.write_bytes(b"already here")

    cfg = Config.default()
    cfg.download_dir = str(download_dir)
    cfg.skip_if_exists = True

    def fail_get(*a, **k):
        raise AssertionError("network should not be called when skipping")

    monkeypatch.setattr(downloader, "_http_get", fail_get)

    out = download_today(cfg, now=fixed_now)
    assert out == existing
    assert existing.read_bytes() == b"already here"


def test_download_today_raises_when_all_fail(tmp_path, monkeypatch, tmp_home):
    download_dir = tmp_path / "out"
    cfg = Config.default()
    cfg.download_dir = str(download_dir)

    def fake_get(url, *, stream=False):
        if "HPImageArchive" in url:
            return _FakeResponse(json_body={"images": [SAMPLE_META]})
        return _FakeResponse(status=404, content_type="text/html")

    monkeypatch.setattr(downloader, "_http_get", fake_get)
    fixed_now = _dt.datetime(2026, 5, 26).astimezone()
    with pytest.raises(DownloadError):
        download_today(cfg, now=fixed_now)
