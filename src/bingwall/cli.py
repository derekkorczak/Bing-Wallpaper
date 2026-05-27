"""Bingwall CLI."""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import List, Optional

from bingwall import __version__, config as cfgmod, paths
from bingwall.config import Config
from bingwall.downloader import DownloadError, download_today
from bingwall.logger import get_logger, setup_logging
from bingwall.scheduler import current_invocation, get_backend

_TIME_RE = re.compile(r"^([01]\d|2[0-3]):([0-5]\d)$")


def _prompt(msg: str, default: Optional[str] = None) -> str:
    suffix = f" [{default}]" if default else ""
    while True:
        try:
            ans = input(f"{msg}{suffix}: ").strip()
        except EOFError:
            ans = ""
        if ans:
            return ans
        if default is not None:
            return default


def _prompt_yes_no(msg: str, default: bool = True) -> bool:
    d = "Y/n" if default else "y/N"
    while True:
        ans = _prompt(f"{msg} ({d})", "Y" if default else "N").lower()
        if ans in ("y", "yes"):
            return True
        if ans in ("n", "no"):
            return False
        print("Please answer y or n.")


def _validate_time(s: str) -> bool:
    return bool(_TIME_RE.match(s))


def _ensure_writable_dir(p: Path) -> bool:
    try:
        p.mkdir(parents=True, exist_ok=True)
        probe = p / ".bingwall-write-test"
        probe.write_text("ok", encoding="utf-8")
        probe.unlink()
        return True
    except OSError:
        return False


def cmd_run(args: argparse.Namespace) -> int:
    cfg = cfgmod.load()
    if cfg is None:
        print(
            "No configuration found. Run `bingwall setup` first, or `bingwall` "
            "with no arguments to launch the first-run wizard.",
            file=sys.stderr,
        )
        return 2
    log = get_logger()
    try:
        path = download_today(cfg)
        print(f"Saved: {path}")
        return 0
    except DownloadError as exc:
        log.error("Download failed: %s", exc)
        print(f"Error: {exc}", file=sys.stderr)
        return 1


def cmd_setup(args: argparse.Namespace) -> int:
    print("=" * 60)
    print(f"Bingwall {__version__} — first-run setup")
    print("=" * 60)

    existing = cfgmod.load()
    cfg = existing or Config.default()

    # 1. Download folder
    while True:
        folder = _prompt(
            "Folder to save Bing images",
            cfg.download_dir or str(paths.default_download_dir()),
        )
        folder_path = Path(folder).expanduser().resolve()
        if _ensure_writable_dir(folder_path):
            cfg.download_dir = str(folder_path)
            break
        print(f"  Could not write to {folder_path}. Try a different folder.")

    # 2. Daily run time
    while True:
        t = _prompt("Time of day to run (HH:MM, 24h)", cfg.schedule_time)
        if _validate_time(t):
            cfg.schedule_time = t
            break
        print("  Please enter time as HH:MM (e.g. 09:00).")

    # 3. Market
    cfg.market = _prompt("Bing market/region code", cfg.market)

    # 4. Save sidecar
    cfg.save_metadata = _prompt_yes_no(
        "Save a .json sidecar with title/copyright next to each image?",
        cfg.save_metadata,
    )

    # 5. Save config
    cfg_path = cfgmod.save(cfg)
    print(f"\nSaved config to {cfg_path}")

    # 6. Scheduling
    install_schedule = _prompt_yes_no(
        "Install automatic daily scheduled task now?", True
    )
    if install_schedule:
        try:
            backend = get_backend()
            backend.install(current_invocation(), cfg.schedule_time)
            print(f"Scheduled daily task installed via {backend.name}.")
        except Exception as exc:  # noqa: BLE001
            print(f"Warning: failed to install scheduled task: {exc}", file=sys.stderr)
            print(
                "You can retry later with `bingwall install`.",
                file=sys.stderr,
            )

    # 7. Run once now
    if _prompt_yes_no("Download today's image right now?", True):
        try:
            path = download_today(cfg)
            print(f"Downloaded: {path}")
        except DownloadError as exc:
            print(f"Download failed: {exc}", file=sys.stderr)

    print(
        "\nSetup complete. To uninstall the scheduled task later, run: "
        "bingwall uninstall"
    )
    return 0


def cmd_install(args: argparse.Namespace) -> int:
    cfg = cfgmod.load()
    if cfg is None:
        print("No configuration found. Run `bingwall setup` first.", file=sys.stderr)
        return 2
    t = args.time or cfg.schedule_time
    if not _validate_time(t):
        print("Invalid --time; expected HH:MM (24h).", file=sys.stderr)
        return 2
    if t != cfg.schedule_time:
        cfg.schedule_time = t
        cfgmod.save(cfg)
    backend = get_backend()
    try:
        backend.install(current_invocation(), t)
        print(f"Scheduled daily task installed via {backend.name} at {t}.")
        return 0
    except Exception as exc:  # noqa: BLE001
        print(f"Failed to install scheduled task: {exc}", file=sys.stderr)
        return 1


def cmd_uninstall(args: argparse.Namespace) -> int:
    backend = get_backend()
    try:
        backend.uninstall()
        print(f"Scheduled task removed via {backend.name}.")
        return 0
    except Exception as exc:  # noqa: BLE001
        print(f"Failed to remove scheduled task: {exc}", file=sys.stderr)
        return 1


def cmd_config(args: argparse.Namespace) -> int:
    cfg = cfgmod.load()
    if cfg is None:
        print("No configuration found. Run `bingwall setup` first.", file=sys.stderr)
        return 2

    if args.set:
        for assignment in args.set:
            if "=" not in assignment:
                print(f"Bad --set value (need key=value): {assignment}", file=sys.stderr)
                return 2
            k, v = assignment.split("=", 1)
            k = k.strip()
            v = v.strip()
            if not hasattr(cfg, k):
                print(f"Unknown config key: {k}", file=sys.stderr)
                return 2
            current = getattr(cfg, k)
            if isinstance(current, bool):
                setattr(cfg, k, v.lower() in ("1", "true", "yes", "y", "on"))
            elif isinstance(current, int):
                try:
                    setattr(cfg, k, int(v))
                except ValueError:
                    print(f"Value for {k} must be int.", file=sys.stderr)
                    return 2
            else:
                setattr(cfg, k, v)
        cfgmod.save(cfg)
        print("Config updated.")
    print(json.dumps(cfg.to_dict(), indent=2))
    print(f"\n(stored at: {cfgmod.config_path()})")
    return 0


def cmd_status(args: argparse.Namespace) -> int:
    backend = get_backend()
    print(f"Backend: {backend.name}")
    print(f"Installed: {backend.is_installed()}")
    print()
    print(backend.status())
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="bingwall",
        description="Download the Bing image of the day on a schedule.",
    )
    parser.add_argument("--version", action="version", version=f"bingwall {__version__}")
    parser.add_argument(
        "-v", "--verbose", action="store_true", help="Verbose logging."
    )

    sub = parser.add_subparsers(dest="command")

    p_setup = sub.add_parser("setup", help="Interactive first-run setup.")
    p_setup.set_defaults(func=cmd_setup)

    p_run = sub.add_parser("run", help="Download today's image.")
    p_run.set_defaults(func=cmd_run)

    p_install = sub.add_parser("install", help="Install the OS scheduled task.")
    p_install.add_argument("--time", help="Time of day HH:MM (24h).", default=None)
    p_install.set_defaults(func=cmd_install)

    p_uninstall = sub.add_parser(
        "uninstall", help="Remove the OS scheduled task."
    )
    p_uninstall.set_defaults(func=cmd_uninstall)

    p_config = sub.add_parser("config", help="Show or edit config.")
    p_config.add_argument(
        "--set",
        action="append",
        metavar="KEY=VALUE",
        help="Set a config value (repeatable).",
    )
    p_config.set_defaults(func=cmd_config)

    p_status = sub.add_parser(
        "status", help="Show scheduler backend status."
    )
    p_status.set_defaults(func=cmd_status)

    return parser


def main(argv: Optional[List[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    setup_logging(verbose=getattr(args, "verbose", False))

    # First-run auto-launch: no subcommand AND no config file -> run setup.
    if args.command is None:
        if not cfgmod.exists():
            return cmd_setup(args)
        parser.print_help()
        return 0

    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
