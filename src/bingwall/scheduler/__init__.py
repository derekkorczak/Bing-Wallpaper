"""Cross-platform scheduler dispatch."""

from __future__ import annotations

import platform
import sys
from pathlib import Path
from typing import List, Optional, Protocol


class SchedulerBackend(Protocol):
    name: str

    def install(self, argv: List[str], time_hhmm: str) -> None: ...

    def uninstall(self) -> None: ...

    def is_installed(self) -> bool: ...

    def status(self) -> str: ...


def get_backend() -> SchedulerBackend:
    system = platform.system()
    if system == "Windows":
        from bingwall.scheduler.windows import WindowsScheduler

        return WindowsScheduler()
    if system == "Darwin":
        from bingwall.scheduler.macos import MacScheduler

        return MacScheduler()
    # Default: Linux and other POSIX.
    from bingwall.scheduler.linux import LinuxScheduler

    return LinuxScheduler()


def current_invocation() -> List[str]:
    """Return the argv-prefix that the scheduler should run to invoke `bingwall run`.

    When frozen by PyInstaller, this is just `[<executable>]`. Otherwise it is
    `[<python>, "-m", "bingwall"]`.
    """
    if getattr(sys, "frozen", False):
        return [str(Path(sys.executable).resolve())]
    return [str(Path(sys.executable).resolve()), "-m", "bingwall"]


__all__ = ["get_backend", "current_invocation", "SchedulerBackend"]
