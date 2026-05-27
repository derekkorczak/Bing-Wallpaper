"""Bing image-of-the-day downloader."""

from __future__ import annotations

import datetime as _dt
import json
import os
import re
import tempfile
import time
from pathlib import Path
from typing import Iterable, List, Optional

import requests

from bingwall.config import Config
from bingwall.logger import get_logger

BING_HOST = "https://www.bing.com"
BING_API = (
    BING_HOST + "/HPImageArchive.aspx?format=js&idx=0&n=1&mkt={market}"
)

# Default request timeout (seconds) and retry policy.
HTTP_TIMEOUT = 30
HTTP_RETRIES = 3
HTTP_BACKOFF = 1.5

USER_AGENT = "bingwall/0.1 (+https://github.com/)"

# Resolutions to try when "UHD" is requested; first hit wins.
UHD_FALLBACKS = ["UHD", "1920x1200", "1920x1080"]


class DownloadError(RuntimeError):
    """Raised when the daily image cannot be downloaded."""


def _http_get(url: str, *, stream: bool = False) -> requests.Response:
    log = get_logger()
    last_exc: Optional[BaseException] = None
    for attempt in range(1, HTTP_RETRIES + 1):
        try:
            resp = requests.get(
                url,
                headers={"User-Agent": USER_AGENT, "Accept": "*/*"},
                timeout=HTTP_TIMEOUT,
                stream=stream,
            )
            if resp.status_code >= 500:
                raise requests.HTTPError(f"server status {resp.status_code}")
            return resp
        except (requests.RequestException, OSError) as exc:
            last_exc = exc
            wait = HTTP_BACKOFF ** attempt
            log.warning("HTTP attempt %d for %s failed: %s (retry in %.1fs)", attempt, url, exc, wait)
            time.sleep(wait)
    raise DownloadError(f"HTTP request failed after {HTTP_RETRIES} retries: {url}") from last_exc


def fetch_metadata(market: str = "en-US") -> dict:
    """Fetch the Bing HPImageArchive JSON and return the first image dict."""
    url = BING_API.format(market=market)
    resp = _http_get(url)
    if resp.status_code != 200:
        raise DownloadError(f"Bing metadata returned HTTP {resp.status_code}")
    try:
        data = resp.json()
    except json.JSONDecodeError as exc:
        raise DownloadError(f"Bing metadata not valid JSON: {exc}") from exc
    images = data.get("images") or []
    if not images:
        raise DownloadError("Bing metadata contained no images")
    return images[0]


_RES_RE = re.compile(r"_\d+x\d+\.jpg$", re.IGNORECASE)


def _strip_resolution(url_or_base: str) -> str:
    """Strip a trailing _WIDTHxHEIGHT.jpg suffix from a URL or urlbase."""
    return _RES_RE.sub("", url_or_base)


def build_image_urls(meta: dict, resolution: str = "UHD") -> List[str]:
    """Construct an ordered list of candidate image URLs to try.

    Bing metadata typically provides:
      - "urlbase": e.g. "/th?id=OHR.Name_EN-US1234567890"
      - "url":     e.g. "/th?id=OHR.Name_EN-US1234567890_1920x1080.jpg&..."

    For UHD we append "_UHD.jpg" to urlbase, with progressive fallbacks. For an
    explicit "WIDTHxHEIGHT" resolution we use that exact size, then fall back
    to whatever the JSON provided.
    """
    urls: List[str] = []
    urlbase = meta.get("urlbase") or ""
    original = meta.get("url") or ""

    if urlbase:
        # Some markets/days include a resolution in urlbase too; strip if so.
        base = _strip_resolution(urlbase)
        if resolution.upper() == "UHD":
            for suffix in UHD_FALLBACKS:
                urls.append(f"{BING_HOST}{base}_{suffix}.jpg")
        else:
            # User-specified resolution first, then UHD fallbacks.
            urls.append(f"{BING_HOST}{base}_{resolution}.jpg")
            for suffix in UHD_FALLBACKS:
                candidate = f"{BING_HOST}{base}_{suffix}.jpg"
                if candidate not in urls:
                    urls.append(candidate)

    if original:
        full_original = original if original.startswith("http") else f"{BING_HOST}{original}"
        if full_original not in urls:
            urls.append(full_original)

    if not urls:
        raise DownloadError("Bing metadata did not contain a usable image URL")
    return urls


def _today_stamp(now: Optional[_dt.datetime] = None) -> str:
    now = now or _dt.datetime.now().astimezone()
    return now.strftime("%Y%m%d")


def _is_image_response(resp: requests.Response) -> bool:
    ctype = (resp.headers.get("Content-Type") or "").lower()
    return ctype.startswith("image/")


def _download_to(path: Path, url: str) -> int:
    """Stream `url` to `path` atomically. Returns number of bytes written."""
    resp = _http_get(url, stream=True)
    if resp.status_code != 200 or not _is_image_response(resp):
        # Drain & close before returning.
        try:
            resp.close()
        finally:
            pass
        raise DownloadError(
            f"image fetch failed (HTTP {resp.status_code}, "
            f"type {resp.headers.get('Content-Type')!r}) for {url}"
        )
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(
        prefix=path.stem + ".", suffix=path.suffix + ".tmp", dir=str(path.parent)
    )
    written = 0
    try:
        with os.fdopen(fd, "wb") as f:
            for chunk in resp.iter_content(chunk_size=64 * 1024):
                if chunk:
                    f.write(chunk)
                    written += len(chunk)
        os.replace(tmp_name, path)
    except BaseException:
        # Ensure no half-written temp file is left behind.
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise
    finally:
        resp.close()
    return written


def _write_sidecar(path: Path, meta: dict, image_url: str, stamp: str) -> None:
    sidecar = {
        "downloaded_at": _dt.datetime.now().astimezone().isoformat(),
        "local_date": stamp,
        "image_url": image_url,
        "bing": meta,
    }
    tmp = path.with_suffix(path.suffix + ".tmp")
    with tmp.open("w", encoding="utf-8") as f:
        json.dump(sidecar, f, indent=2, ensure_ascii=False)
    os.replace(tmp, path)


def download_today(cfg: Config, *, now: Optional[_dt.datetime] = None) -> Path:
    """Download today's Bing image according to `cfg`. Returns the saved path."""
    log = get_logger()
    if not cfg.download_dir:
        raise DownloadError("download_dir not configured")
    target_dir = Path(cfg.download_dir).expanduser()
    target_dir.mkdir(parents=True, exist_ok=True)

    stamp = _today_stamp(now)
    out_path = target_dir / f"{stamp}.jpg"
    sidecar_path = target_dir / f"{stamp}.json"

    if cfg.skip_if_exists and out_path.exists():
        log.info("Skipping download; %s already exists", out_path)
        return out_path

    log.info("Fetching Bing metadata (market=%s)", cfg.market)
    meta = fetch_metadata(cfg.market)
    urls = build_image_urls(meta, cfg.resolution)

    last_err: Optional[Exception] = None
    for url in urls:
        try:
            log.info("Trying %s", url)
            n = _download_to(out_path, url)
            log.info("Saved %s (%d bytes) from %s", out_path, n, url)
            if cfg.save_metadata:
                _write_sidecar(sidecar_path, meta, url, stamp)
                log.info("Wrote sidecar %s", sidecar_path)
            return out_path
        except DownloadError as exc:
            log.warning("URL failed: %s", exc)
            last_err = exc
            continue
    raise DownloadError(
        f"All candidate URLs failed for {stamp}: {[u for u in urls]}"
    ) from last_err


__all__ = [
    "DownloadError",
    "fetch_metadata",
    "build_image_urls",
    "download_today",
]
