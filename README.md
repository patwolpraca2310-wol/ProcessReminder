# ProcessReminder

A Windows desktop application that reminds you about recurring business processes and keeps
overdue ones visible until they are done. The application itself is called **Moje Procesy 2.0**
("My Processes") and its interface is in Polish.

![Today view, light theme](docs/screenshots/today-light.png)

![All processes, dark theme](docs/screenshots/all-processes-dark.png)

*Screenshots show fictional demo data with a simulated completion history.*

## The business problem

Teams run many routine duties that are easy to forget: a check every Monday, a report on the 1st,
an access review once a quarter. A calendar reminder is easy to dismiss and lose. ProcessReminder
keeps one list of recurring processes, shows what is due today and what is overdue, and only clears
an item once it has been ticked off.

## Features

- Eight schedules: daily, weekly (Monday or Tuesday), every two weeks, monthly (1st or 15th),
  quarterly and half-yearly
- "Today" view split into overdue, due today and done today, with a daily progress ring
- Add, edit and delete processes (with undo), with notes and an optional web link
- Reminder pop-up with a 15-minute snooze, system tray icon with a task counter
- Optional start with Windows
- Search, light and dark theme
- Automatic backup copy of every data file, recovery of damaged files, export to JSON
- Per-user installer and uninstaller (no administrator rights needed)

## Technology

| Area | Used |
|---|---|
| Language | Python |
| User interface | CustomTkinter, Tkinter canvas, Pillow for anti-aliased graphics |
| System integration | pystray (tray icon), `winreg` (autostart), loopback socket (single instance) |
| Packaging | PyInstaller, custom installer written in Python |
| Quality | pytest, Ruff, Bandit, pip-audit, Gitleaks, GitHub Actions |

## Architecture and data storage

```
app.py                 application: data layer, scheduling rules, user interface
domyslne_procesy.py    the eight fictional example processes (single source)
instalator.py          installer and uninstaller
zbuduj_instalator.py   builds dist/Instalator.exe
tools/generate_icon.py draws the application icon
tests/                 pytest suite
```

All data stays on the local computer in `%APPDATA%\MojeProcesy`:

| File | Content |
|---|---|
| `procesy.json` | list of processes |
| `stan.json` | date each process was last completed |
| `ustawienia.json` | theme and reminder settings |
| `instancja.token` | random secret that protects the single-instance channel |

Every write goes to a temporary file first and then replaces the original atomically; the previous
valid version is kept as `.bak`. More detail: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

## Example business uses

- **Office administration** - supplier invoices, archive and backup checks
- **IT** - quarterly access reviews, account clean-up, update windows
- **Marketing** - weekly campaign review, monthly performance report
- **Project management** - weekly planning, fortnightly progress review
- **Quality and compliance** - half-yearly review of procedures

## Running from source

Requires Windows and Python (tested with Python 3.12 on Windows 11).

```powershell
git clone https://github.com/patwolpraca2310-wol/ProcessReminder.git
cd ProcessReminder
py -3.12 -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
pythonw app.py
```

On first start the application creates eight example processes with an empty history. Delete them
and add your own; deleted examples do not come back. To try the application without touching your
normal data, set the data folder first: `$env:MOJEPROCESY_DANE = "$env:TEMP\processreminder-demo"`.

## Building the installer

```powershell
pip install -r requirements-dev.txt
python zbuduj_instalator.py
```

The result is `dist\Instalator.exe`, a single file meant to run without Python on the target
computer. It installs to `%LOCALAPPDATA%\Programs\MojeProcesy`. The executable is not code-signed,
so Windows SmartScreen may warn on first run.

## Privacy

- No accounts, telemetry, analytics or external APIs; the application does not connect to any
  remote server.
- The only socket listens on `127.0.0.1` and is used by a second launch and by the installer.
- Links are opened in your browser only when you click them, and only `http`/`https` is accepted.
- Data files are plain, unencrypted JSON. Do not store passwords or other secrets in notes.

## Tests

Checks actually run locally on 30 December 2026 (Windows 11, Python 3.12.10):

| Check | Result and scope |
|---|---|
| pytest | 108 passed, also in a freshly created virtual environment |
| Ruff | no findings |
| Bandit | no findings (two rules skipped globally and a few lines annotated, see `pyproject.toml`) |
| pip-audit | one Pillow advisory reported (CVE-2026-137940, no fixed release, not reachable); nothing else |
| Gitleaks 8.30.1 | no leaks found in the repository files |
| UI smoke test | main views, search and dialogs exercised without callback exceptions |
| Packaged build | installer built (not run); packaged application started, ignored an unauthenticated command and closed on `--zakoncz` |

Every push to `main` and every pull request runs these checks in GitHub Actions; the Actions tab
shows the current results. The table above records a local run.

```powershell
pip install -r requirements-dev.txt
python -m pytest
```

Installer tests use temporary folders and an in-memory fake registry. The installer and
uninstaller have **not** been exercised on a real Windows installation.

## Known limitations

- Windows only; the user interface is in Polish only.
- Only the most recent due date counts: several missed periods show as one overdue item, and a
  daily process is simply "due today" again the next day.
- Public holidays and weekends are not taken into account.
- Reminders appear only while the application is running.
- One backup generation per data file; no synchronisation between computers.
- If another program or another Windows user already holds port 47615, the application still starts
  but without the single-instance protection.
- [CVE-2026-137940](https://osv.dev/vulnerability/GHSA-rr9w-vmjp-9cg9) (Pillow `ImageMath`
  divide/modulo crash) has no fixed release at the time of writing. The application does not use
  `ImageMath`; see the assessment in [SECURITY.md](SECURITY.md).

## Use of AI coding agents

AI coding agents were used while creating this application, and Claude Code was used to prepare
it for publication (code review, fixes, tests and documentation).

## Rights

© 2026 the author of ProcessReminder. All rights reserved. No open-source licence is granted for
the project's own code; see [LICENSE](LICENSE). Third-party components keep their own licences:
[THIRD_PARTY_LICENSES.md](THIRD_PARTY_LICENSES.md).
