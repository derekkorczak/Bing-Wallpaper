"""macOS scheduler backend using launchd."""

from __future__ import annotations

import os
import plistlib
import subprocess
from pathlib import Path
from typing import List

from bingwall.logger import get_logger

LABEL = "com.bingwall.daily"


def _plist_path() -> Path:
    return Path.home() / "Library" / "LaunchAgents" / f"{LABEL}.plist"


def _parse_hhmm(s: str) -> tuple[int, int]:
    h, m = s.split(":")
    return int(h), int(m)


class MacScheduler:
    name = "macos-launchd"

    def install(self, argv: List[str], time_hhmm: str) -> None:
        log = get_logger()
        hour, minute = _parse_hhmm(time_hhmm)
        plist_path = _plist_path()
        plist_path.parent.mkdir(parents=True, exist_ok=True)

        program_args = list(argv) + ["run"]
        log_path = Path.home() / "Library" / "Logs" / "bingwall"
        log_path.mkdir(parents=True, exist_ok=True)

        data = {
            "Label": LABEL,
            "ProgramArguments": program_args,
            "StartCalendarInterval": {"Hour": hour, "Minute": minute},
            "RunAtLoad": False,
            "StandardOutPath": str(log_path / "launchd.out.log"),
            "StandardErrorPath": str(log_path / "launchd.err.log"),
        }
        with plist_path.open("wb") as f:
            plistlib.dump(data, f)
        log.info("Wrote launchd plist: %s", plist_path)

        # Unload first (ignore errors), then load.
        subprocess.run(
            ["launchctl", "unload", str(plist_path)], capture_output=True, text=True
        )
        result = subprocess.run(
            ["launchctl", "load", "-w", str(plist_path)],
            capture_output=True,
            text=True,
        )
        if result.returncode != 0:
            raise RuntimeError(
                f"launchctl load failed (rc={result.returncode}): "
                f"{result.stdout.strip()} {result.stderr.strip()}"
            )

    def uninstall(self) -> None:
        log = get_logger()
        plist_path = _plist_path()
        if plist_path.exists():
            subprocess.run(
                ["launchctl", "unload", "-w", str(plist_path)],
                capture_output=True,
                text=True,
            )
            try:
                os.unlink(plist_path)
                log.info("Removed launchd plist: %s", plist_path)
            except OSError as exc:
                raise RuntimeError(f"failed to remove plist: {exc}") from exc

    def is_installed(self) -> bool:
        return _plist_path().exists()

    def status(self) -> str:
        if not _plist_path().exists():
            return "Not installed."
        result = subprocess.run(
            ["launchctl", "list", LABEL], capture_output=True, text=True
        )
        if result.returncode != 0:
            return f"Plist exists at {_plist_path()} but not loaded."
        return result.stdout.strip()
