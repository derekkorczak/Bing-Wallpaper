# bingwall

Cross-platform CLI that downloads the **Bing image of the day** in UHD and saves
it to a folder you choose, named `YYYYMMDD.jpg`. On first launch it walks you
through a short setup wizard and **registers an OS-native scheduled task for
you** — you never have to touch Task Scheduler, launchd, or cron yourself.

Runs on **Windows**, **macOS**, and **Linux**.

---

## Quick start (end-user binaries)

1. Download the binary for your OS from the Releases page:
   - Windows: `bingwall-windows-x64.exe`
   - macOS (Apple Silicon): `bingwall-macos-arm64`
   - macOS (Intel): `bingwall-macos-x64`
   - Linux: `bingwall-linux-x64`
2. Put it somewhere stable (e.g. `C:\Tools\bingwall.exe`, `/usr/local/bin/bingwall`).
   The scheduler will record this exact path, so don't move the binary after setup.
3. Run it once. The first-run wizard launches automatically:
   ```
   bingwall
   ```
   Answer the prompts (folder, time of day) and let it install the scheduled
   task. Done.

### macOS unsigned-binary note

The released binaries are not Apple-signed. The first time you run it macOS
may block it; either right-click → Open, or run:

```sh
xattr -d com.apple.quarantine ./bingwall-macos-arm64
```

---

## Commands

```
bingwall                # first run -> setup wizard; otherwise prints help
bingwall setup          # re-run the interactive setup wizard
bingwall run            # download today's image now (this is what the scheduler calls)
bingwall install        # (re)install the scheduled task
bingwall uninstall      # remove the scheduled task
bingwall status         # show scheduler backend + status
bingwall config         # show current config (use --set key=value to edit)
bingwall --version
```

### Config keys

Shown by `bingwall config`. Editable with `bingwall config --set key=value`:

| Key              | Default              | Notes                                          |
| ---------------- | -------------------- | ---------------------------------------------- |
| `download_dir`   | `~/Pictures/BingDaily` | Where images are saved                       |
| `market`         | `en-US`              | Bing market code (e.g. `en-GB`, `de-DE`, `ja-JP`) |
| `resolution`     | `UHD`                | `UHD` (with fallbacks) or e.g. `1920x1080`     |
| `save_metadata`  | `true`               | Write `YYYYMMDD.json` sidecar                  |
| `skip_if_exists` | `true`               | Don't redownload if today's file already exists |
| `schedule_time`  | `09:00`              | 24h `HH:MM` local time                         |

---

## Where things live

| Path                          | Windows                                  | macOS                                            | Linux                                            |
| ----------------------------- | ---------------------------------------- | ------------------------------------------------ | ------------------------------------------------ |
| Config                        | `%APPDATA%\bingwall\config.json`         | `~/Library/Application Support/bingwall/config.json` | `$XDG_CONFIG_HOME/bingwall/config.json`        |
| Log                           | `%LOCALAPPDATA%\bingwall\bingwall.log`   | `~/Library/Logs/bingwall/bingwall.log`           | `$XDG_STATE_HOME/bingwall/bingwall.log`          |
| Scheduled task                | Task Scheduler: `BingWallDaily`          | `~/Library/LaunchAgents/com.bingwall.daily.plist` | `systemd --user` timer `bingwall.timer` (or cron) |

The log is rotating (1 MB × 3 backups) — check it if a scheduled run misbehaves.

---

## Scheduling details

`bingwall` chooses the right backend for the OS automatically:

- **Windows** — registers a per-user Daily task via `schtasks.exe` named
  `BingWallDaily`. No admin required.
- **macOS** — writes a `LaunchAgent` plist with `StartCalendarInterval` and
  loads it via `launchctl`.
- **Linux** — prefers `systemd --user` (`bingwall.timer` + `bingwall.service`,
  with `Persistent=true` so missed runs catch up). Falls back to `cron`
  (lines are tagged `# bingwall-managed` for clean uninstall). On systemd
  systems it tries `loginctl enable-linger` so the timer keeps firing when
  you're logged out; if that fails it logs a warning but otherwise succeeds.

To remove the scheduled task on any OS:

```
bingwall uninstall
```

---

## Developing from source

```sh
git clone <your-repo>
cd bingwall
python -m pip install -e ".[dev]"
python -m pytest
python -m bingwall --help
```

### Build a single-file binary locally

```sh
pip install pyinstaller
pyinstaller --onefile --name bingwall src/bingwall/__main__.py
# binary in dist/
```

### CI

`.github/workflows/build.yml` runs the test suite on Windows / macOS x64 /
macOS arm64 / Linux, then builds a PyInstaller single-file binary on each. On a
`v*` tag push it attaches all four binaries to a GitHub Release.

---

## Project layout

```
bingwall/
├── pyproject.toml
├── README.md
├── .github/workflows/build.yml
├── src/bingwall/
│   ├── __init__.py
│   ├── __main__.py
│   ├── cli.py
│   ├── config.py
│   ├── downloader.py
│   ├── logger.py
│   ├── paths.py
│   └── scheduler/
│       ├── __init__.py    # dispatch
│       ├── windows.py     # schtasks
│       ├── macos.py       # launchd
│       └── linux.py       # systemd --user + cron fallback
└── tests/
    ├── conftest.py
    ├── test_config.py
    ├── test_downloader.py
    └── test_scheduler.py
```

---

## License

MIT
