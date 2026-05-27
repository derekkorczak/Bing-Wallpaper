"""Windows scheduler backend using schtasks.exe."""

from __future__ import annotations

import subprocess
from typing import List

from bingwall.logger import get_logger

TASK_NAME = "BingWallDaily"


def _quote_arg(a: str) -> str:
    # schtasks /TR expects a single quoted string for command + args.
    # Wrap each token in double quotes, escaping any embedded quotes.
    if not a:
        return '""'
    if any(c.isspace() for c in a) or '"' in a:
        return '"' + a.replace('"', '\\"') + '"'
    return a


def _build_tr(argv: List[str]) -> str:
    return " ".join(_quote_arg(a) for a in argv) + " run"


class WindowsScheduler:
    name = "windows-schtasks"

    def install(self, argv: List[str], time_hhmm: str) -> None:
        log = get_logger()
        tr = _build_tr(argv)
        cmd = [
            "schtasks",
            "/Create",
            "/TN",
            TASK_NAME,
            "/TR",
            tr,
            "/SC",
            "DAILY",
            "/ST",
            time_hhmm,
            "/F",
        ]
        log.info("Registering Windows scheduled task: %s", " ".join(cmd))
        result = subprocess.run(cmd, capture_output=True, text=True)
        if result.returncode != 0:
            raise RuntimeError(
                f"schtasks /Create failed (rc={result.returncode}): "
                f"{result.stdout.strip()} {result.stderr.strip()}"
            )

    def uninstall(self) -> None:
        log = get_logger()
        cmd = ["schtasks", "/Delete", "/TN", TASK_NAME, "/F"]
        log.info("Removing Windows scheduled task: %s", TASK_NAME)
        result = subprocess.run(cmd, capture_output=True, text=True)
        if result.returncode != 0 and "cannot find" not in (
            result.stderr + result.stdout
        ).lower():
            raise RuntimeError(
                f"schtasks /Delete failed (rc={result.returncode}): "
                f"{result.stdout.strip()} {result.stderr.strip()}"
            )

    def is_installed(self) -> bool:
        result = subprocess.run(
            ["schtasks", "/Query", "/TN", TASK_NAME],
            capture_output=True,
            text=True,
        )
        return result.returncode == 0

    def status(self) -> str:
        result = subprocess.run(
            ["schtasks", "/Query", "/TN", TASK_NAME, "/V", "/FO", "LIST"],
            capture_output=True,
            text=True,
        )
        if result.returncode != 0:
            return "Not installed."
        return result.stdout.strip()
