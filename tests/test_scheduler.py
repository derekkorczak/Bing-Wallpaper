"""Tests for scheduler backends using subprocess monkeypatching."""

from __future__ import annotations

import subprocess
from typing import List

import pytest


class _FakeProc:
    def __init__(self, rc=0, stdout="", stderr=""):
        self.returncode = rc
        self.stdout = stdout
        self.stderr = stderr


def test_windows_install_invokes_schtasks(monkeypatch, tmp_home):
    from bingwall.scheduler.windows import WindowsScheduler, TASK_NAME

    calls: List[List[str]] = []

    def fake_run(cmd, capture_output=True, text=True, **kw):
        calls.append(cmd)
        return _FakeProc(0)

    monkeypatch.setattr(subprocess, "run", fake_run)
    WindowsScheduler().install(["C:\\bin\\bingwall.exe"], "09:00")

    assert calls, "schtasks should be invoked"
    cmd = calls[0]
    assert cmd[0] == "schtasks"
    assert "/Create" in cmd
    assert TASK_NAME in cmd
    assert "09:00" in cmd
    # /TR value should include `run` and the binary.
    tr_idx = cmd.index("/TR")
    tr_value = cmd[tr_idx + 1]
    assert "bingwall.exe" in tr_value
    assert tr_value.endswith(" run")


def test_windows_uninstall_invokes_schtasks_delete(monkeypatch, tmp_home):
    from bingwall.scheduler.windows import WindowsScheduler

    calls: List[List[str]] = []

    def fake_run(cmd, capture_output=True, text=True, **kw):
        calls.append(cmd)
        return _FakeProc(0)

    monkeypatch.setattr(subprocess, "run", fake_run)
    WindowsScheduler().uninstall()
    assert any("/Delete" in c for c in calls)


def test_macos_install_writes_plist_and_loads(monkeypatch, tmp_home):
    from bingwall.scheduler import macos as macmod

    calls: List[List[str]] = []

    def fake_run(cmd, capture_output=True, text=True, **kw):
        calls.append(cmd)
        return _FakeProc(0)

    monkeypatch.setattr(subprocess, "run", fake_run)
    macmod.MacScheduler().install(["/usr/local/bin/bingwall"], "08:15")

    plist = tmp_home / "Library" / "LaunchAgents" / "com.bingwall.daily.plist"
    assert plist.exists()
    content = plist.read_bytes()
    assert b"com.bingwall.daily" in content
    assert b"/usr/local/bin/bingwall" in content
    assert b"<integer>8</integer>" in content
    assert b"<integer>15</integer>" in content

    # launchctl load -w should have been called.
    assert any("load" in c and "-w" in c for c in calls)


def test_macos_uninstall_removes_plist(monkeypatch, tmp_home):
    from bingwall.scheduler import macos as macmod

    monkeypatch.setattr(
        subprocess,
        "run",
        lambda *a, **kw: _FakeProc(0),
    )
    macmod.MacScheduler().install(["/usr/local/bin/bingwall"], "08:00")
    plist = tmp_home / "Library" / "LaunchAgents" / "com.bingwall.daily.plist"
    assert plist.exists()
    macmod.MacScheduler().uninstall()
    assert not plist.exists()


def test_linux_systemd_install_writes_units(monkeypatch, tmp_home):
    from bingwall.scheduler import linux as linmod

    monkeypatch.setattr(linmod, "_have_systemd_user", lambda: True)

    def fake_run(cmd, *a, **kw):
        # Pretend everything succeeds.
        return _FakeProc(0)

    monkeypatch.setattr(linmod, "_run", fake_run)

    linmod.LinuxScheduler().install(["/usr/bin/bingwall"], "06:45")

    service = linmod._service_path()
    timer = linmod._timer_path()
    assert service.exists()
    assert timer.exists()
    svc = service.read_text(encoding="utf-8")
    assert "ExecStart=/usr/bin/bingwall run" in svc
    tmr = timer.read_text(encoding="utf-8")
    assert "OnCalendar=*-*-* 06:45:00" in tmr
    assert "Persistent=true" in tmr


def test_linux_cron_fallback(monkeypatch, tmp_home):
    from bingwall.scheduler import linux as linmod

    monkeypatch.setattr(linmod, "_have_systemd_user", lambda: False)
    # Pretend crontab binary exists.
    monkeypatch.setattr(linmod.shutil, "which", lambda name: "/usr/bin/" + name)

    written = {}

    def fake_read():
        return ""

    def fake_write(content):
        written["content"] = content

    monkeypatch.setattr(linmod, "_read_crontab", fake_read)
    monkeypatch.setattr(linmod, "_write_crontab", fake_write)

    linmod.LinuxScheduler().install(["/usr/bin/bingwall"], "07:05")
    assert "bingwall-managed" in written["content"]
    # Minute then hour: "5 7 * * *"
    assert written["content"].startswith("5 7 * * *")


def test_dispatch_returns_correct_backend(monkeypatch):
    import platform as _plat

    from bingwall import scheduler

    monkeypatch.setattr(_plat, "system", lambda: "Windows")
    assert scheduler.get_backend().__class__.__name__ == "WindowsScheduler"
    monkeypatch.setattr(_plat, "system", lambda: "Darwin")
    assert scheduler.get_backend().__class__.__name__ == "MacScheduler"
    monkeypatch.setattr(_plat, "system", lambda: "Linux")
    assert scheduler.get_backend().__class__.__name__ == "LinuxScheduler"
