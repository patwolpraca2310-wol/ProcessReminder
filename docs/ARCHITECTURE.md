# Technical documentation

Code identifiers and comments are in Polish, matching the user interface.

## Components

`app.py` is organised in sections:

| Section | Responsibility |
|---|---|
| Data | JSON read/write, backup, recovery, validation, URL check |
| Due dates | pure functions: is a process due, last due date, next date, overdue |
| System | autostart, single instance, Windows window helpers |
| Graphics and fonts | Pillow-rendered rounded shapes, progress ring, tray icon |
| `ListaKart` | the card list, drawn on one `Canvas` for speed |
| Dialogs | confirmation, process form, settings, reminder pop-up |
| `App` | main window, views, actions, tray and reminder loop |

## Data model

`procesy.json` is a list of:

```json
{"id": "3f2a9c1b7d4e", "nazwa": "Planowanie tygodnia", "czestotliwosc": "tygodniowo",
 "link": "", "uwagi": "Cele na tydzień.", "dodano": "2026-12-30"}
```

`stan.json` maps a process id to the date it was last completed:

```json
{"ostatnio_zrobione": {"3f2a9c1b7d4e": "2026-12-28"}}
```

## Scheduling rules

| `czestotliwosc` | Due on |
|---|---|
| `codziennie` | every day |
| `tygodniowo` | Monday |
| `tygodniowo_wt` | Tuesday |
| `co_2_tygodnie` | every second Monday, counted from 5 January 2026 |
| `miesiecznie` | 1st day of the month |
| `miesiecznie_15` | 15th day of the month |
| `co_3_miesiace` | 1 January, April, July, October |
| `co_6_miesiecy` | 1 January and 1 July |

Counting fortnights from a fixed anchor (instead of ISO week parity) keeps the 14-day rhythm across
years with 53 weeks.

A process is **pending** when it was last completed before its most recent due date. A process that
was never completed is not pending for due dates earlier than the day it was added.

## Data safety

1. Write to `<file>.tmp`, flush and `fsync`.
2. If the current file is valid JSON, copy it to `<file>.bak`.
3. Replace the file atomically with `os.replace`.

On load, a file that cannot be parsed or has the wrong top-level type is renamed to
`*.uszkodzony-<timestamp>.json` and the backup is used. Invalid entries are dropped only after the
original has been copied to `*.odrzucone-<timestamp>.json`. Files with a UTF-8 BOM are accepted.

## Single instance

The first instance listens on `127.0.0.1:47615`. A command has the form `<token> pokaz` or
`<token> zakoncz`, where the token is read from the current user's data folder. Anything else is
ignored. The listener confirms with `OK`; without that confirmation a second launch assumes the port
belongs to someone else and starts normally.

## Installer safety

- Installs only into a new or empty folder, or over its own previous installation
  (marker file `zainstalowane.txt`). Drive roots and the data folder are refused.
- Uninstall removes only `_internal`, `MojeProcesy.exe`, `Odinstaluj.exe` and the marker; other
  files stay. User data is deleted only when the user ticks the box.
- Windows tools (PowerShell, `taskkill`, `cmd`) are started by full path, so a file planted next to
  the installer cannot take their place.
- Values passed into PowerShell scripts are quoted, including typographic apostrophes.

## Build

`zbuduj_instalator.py` runs PyInstaller twice: first the application as a folder, which is zipped,
then the installer as a single file containing that archive.
