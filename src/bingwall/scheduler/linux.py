"""Linux scheduler backend: systemd --user (preferred) with cron fallback."""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path
from typing import List, Optional

from bingwall.logger import get_logger

SYSTEMD_UNIT = "bingwall"
CRON_MARKER = "# bingwall-managed"


def _systemd_user_dir() -> Path:
    base = os.environ.get("XDG_CONFIG_HOME") or str(Path.home() / ".config")
    return Path(base) / "systemd" / "user"


def _service_path() -> Path:
    return _systemd_user_dir() / f"{SYSTEMD_UNIT}.service"


def _timer_path() -> Path:
    return _systemd_user_dir() / f"{SYSTEMD_UNIT}.timer"


def _have_systemd_user() -> bool:
    if not shutil.which("systemctl"):
        return False
    result = subprocess.run(
        ["systemctl", "--user", "is-system-running"],
        capture_output=True,
        text=True,
    )
    # Even "degraded" or "starting" means user systemd is alive.
    out = (result.stdout + result.stderr).strip().lower()
    return result.returncode in (0, 1) and out not in ("", "offline", "unknown")


def _quote_exec(argv: List[str]) -> str:
    # systemd ExecStart needs spaces in tokens escaped or the whole token quoted.
    parts = []
    for a in argv:
        if not a or any(c.isspace() for c in a) or '"' in a:
            parts.append('"' + a.replace('"', '\\"') + '"')
        else:
            parts.append(a)
    return " ".join(parts)


def _write_systemd_units(argv: List[str], time_hhmm: str) -> None:
    unit_dir = _systemd_user_dir()
    unit_dir.mkdir(parents=True, exist_ok=True)

    exec_line = _quote_exec(list(argv) + ["run"])
    service = (
        "[Unit]\n"
        "Description=Bingwall daily image download\n"
        "After=network-online.target\n"
        "Wants=network-online.target\n"
        "\n"
        "[Service]\n"
        "Type=oneshot\n"
        f"ExecStart={exec_line}\n"
    )
    timer = (
        "[Unit]\n"
        "Description=Run Bingwall daily\n"
        "\n"
        "[Timer]\n"
        f"OnCalendar=*-*-* {time_hhmm}:00\n"
        "Persistent=true\n"
        f"Unit={SYSTEMD_UNIT}.service\n"
        "\n"
        "[Install]\n"
        "WantedBy=timers.target\n"
    )
    _service_path().write_text(service, encoding="utf-8")
    _timer_path().write_text(timer, encoding="utf-8")


def _run(cmd: List[str]) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, capture_output=True, text=True)


def _install_systemd(argv: List[str], time_hhmm: str) -> None:
    log = get_logger()
    _write_systemd_units(argv, time_hhmm)
    for cmd in (
        ["systemctl", "--user", "daemon-reload"],
        ["systemctl", "--user", "enable", "--now", f"{SYSTEMD_UNIT}.timer"],
    ):
        result = _run(cmd)
        if result.returncode != 0:
            raise RuntimeError(
                f"{' '.join(cmd)} failed (rc={result.returncode}): "
                f"{result.stdout.strip()} {result.stderr.strip()}"
            )
    # Best-effort linger so the timer fires while user is logged out.
    linger = _run(["loginctl", "enable-linger", os.environ.get("USER", "")])
    if linger.returncode != 0:
        log.warning(
            "loginctl enable-linger failed (may need sudo); timer will only "
            "run while you are logged in: %s",
            (linger.stderr or linger.stdout).strip(),
        )


def _uninstall_systemd() -> None:
    log = get_logger()
    for cmd in (
        ["systemctl", "--user", "disable", "--now", f"{SYSTEMD_UNIT}.timer"],
        ["systemctl", "--user", "daemon-reload"],
    ):
        _run(cmd)
    for p in (_service_path(), _timer_path()):
        if p.exists():
            try:
                os.unlink(p)
                log.info("Removed %s", p)
            except OSError:
                pass


def _read_crontab() -> Optional[str]:
    result = _run(["crontab", "-l"])
    if result.returncode != 0:
        # No crontab yet is normal.
        return ""
    return result.stdout


def _write_crontab(content: str) -> None:
    proc = subprocess.run(
        ["crontab", "-"], input=content, text=True, capture_output=True
    )
    if proc.returncode != 0:
        raise RuntimeError(
            f"crontab write failed (rc={proc.returncode}): "
            f"{proc.stdout.strip()} {proc.stderr.strip()}"
        )


def _install_cron(argv: List[str], time_hhmm: str) -> None:
    if not shutil.which("crontab"):
        raise RuntimeError(
            "Neither systemd --user nor `crontab` is available; cannot "
            "install a scheduled task automatically."
        )
    hour, minute = time_hhmm.split(":")
    cmd = " ".join(_quote_exec_shell(a) for a in list(argv) + ["run"])
    line = f"{int(minute)} {int(hour)} * * * {cmd} {CRON_MARKER}\n"

    existing = _read_crontab() or ""
    # Remove any prior bingwall-managed lines.
    filtered = "\n".join(
        l for l in existing.splitlines() if CRON_MARKER not in l
    )
    if filtered and not filtered.endswith("\n"):
        filtered += "\n"
    _write_crontab(filtered + line)


def _quote_exec_shell(a: str) -> str:
    if not a:
        return "''"
    if any(c in a for c in " \t\"'$`\\"):
        return "'" + a.replace("'", "'\"'\"'") + "'"
    return a


def _uninstall_cron() -> None:
    existing = _read_crontab()
    if existing is None:
        return
    filtered = "\n".join(l for l in existing.splitlines() if CRON_MARKER not in l)
    if filtered and not filtered.endswith("\n"):
        filtered += "\n"
    _write_crontab(filtered)


class LinuxScheduler:
    name = "linux"

    def install(self, argv: List[str], time_hhmm: str) -> None:
        log = get_logger()
        if _have_systemd_user():
            log.info("Installing systemd --user timer")
            _install_systemd(argv, time_hhmm)
            return
        log.info("systemd --user not available; falling back to cron")
        _install_cron(argv, time_hhmm)

    def uninstall(self) -> None:
        # Attempt both; either may be a no-op.
        if _service_path().exists() or _timer_path().exists():
            _uninstall_systemd()
        if shutil.which("crontab"):
            _uninstall_cron()

    def is_installed(self) -> bool:
        if _timer_path().exists():
            return True
        existing = _read_crontab() or ""
        return CRON_MARKER in existing

    def status(self) -> str:
        lines = []
        if _timer_path().exists():
            result = _run(["systemctl", "--user", "status", f"{SYSTEMD_UNIT}.timer"])
            lines.append(result.stdout.strip() or "(no systemd status)")
        existing = _read_crontab() or ""
        cron_lines = [l for l in existing.splitlines() if CRON_MARKER in l]
        if cron_lines:
            lines.append("cron:\n" + "\n".join(cron_lines))
        return "\n\n".join(lines) if lines else "Not installed."
