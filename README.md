# NanoApp

[![CI](https://github.com/kodai2199/nanoapp/actions/workflows/ci.yml/badge.svg)](https://github.com/kodai2199/nanoapp/actions/workflows/ci.yml)

A desktop app for physics-lab experiments: it drives instruments, runs experiments and keeps the data.
Instruments, experiments and analyses are plugins written in plain Python, each in its own environment.

NanoApp is being rewritten from an older Tkinter app and is not ready for the lab yet. The design is
written down before the code: see [`specs/`](specs/), starting with `constitution.html`, `tech_stack.html`
and `roadmap.html` (open them in a browser).

## Install

One line installs NanoApp with its own Python and an icon, and starts it. It needs no administrator rights and changes
nothing outside your own folders. Run the same line again to repair or update.

Windows (PowerShell):

```powershell
powershell -ExecutionPolicy ByPass -c "irm https://raw.githubusercontent.com/kodai2199/nanoapp/master/install.ps1 | iex"
```

macOS and Linux:

```sh
curl -LsSf https://raw.githubusercontent.com/kodai2199/nanoapp/master/install.sh | sh
```

`NANOAPP_VERSION=0.7.0` (set it first on Windows) installs that release instead of the newest.

The [release page](https://github.com/kodai2199/nanoapp/releases/latest) also has:

- an installer to double-click, for whoever would rather not paste a line: `NanoApp-Setup.exe` (Windows),
  `Install-NanoApp-macos.zip` with `Install NanoApp.command` inside (macOS) and `install-nanoapp.sh` (Linux);
- a zip per system (`NanoApp-<version>-windows.zip`, `-macos.zip`, `-linux.zip`) to unpack anywhere: it carries its own Python
  and runs with no network;
- on Linux, `NanoApp-<version>-x86_64.AppImage`: the same as the Linux zip in one file; `chmod +x` it and run it.

The installers and zips are not signed: Windows shows "Windows protected your PC" (More info, Run anyway) and macOS asks
you to right-click and choose Open the first time. Package managers: `winget install kodai2199.NanoApp` (Windows),
`brew install kodai2199/nanoapp/nanoapp` then `nanoapp --shortcuts` (macOS), the AUR package `nanoapp-bin` (Arch Linux).
The guide's page "Install and update" (`guide/en/use/install.md`) says more, with updating and uninstalling.

## Development

You need [uv](https://docs.astral.sh/uv/); it downloads Python by itself.

```bash
uv sync
uv run pytest
uv run ruff check
```

After you change a text in the QML (`qsTr`) or a bridge in `src/nanoapp/bridges/`, refresh what is generated from
it; CI fails when it is out of date:

```bash
uv run python scripts/translations.py   # app_en.ts, app_it.ts and their .qm in src/nanoapp/i18n/
uv run python scripts/bridge_types.py   # the types qmllint uses for NanoApp.Bridge
```

Both take `--check`, which changes nothing and exits 1 when a file is out of date. Lint the QML with
`git ls-files 'src/nanoapp/qml/**/*.qml' | xargs uv run pyside6-qmllint --max-warnings 0 -I src/nanoapp/qml`.
It catches a misspelt bridge property or method in a read or a call; it does not check how many arguments a call has,
nor an assignment to a member that does not exist.

## Guide

The guide (using the app, writing plugins; English and Italian) is Markdown under `guide/`, built by
[Zensical](https://zensical.org/) into `src/nanoapp/guide/`, which Help opens. The build is not committed.

```bash
uv run python scripts/guide.py build      # both languages into src/nanoapp/guide/ (--out DIR for another place)
uv run python scripts/guide.py check      # build to a temp folder; same pages and ids, links, no network, names as in the app
uv run python scripts/guide.py pictures   # remake the pictures from guide/pictures.toml (--only NAME ...)
uv run python scripts/guide.py serve      # preview one language while writing (--lang it)
```

## Layout

| Path | What |
|---|---|
| `src/nanoapp/` | The app: the window and its QML (`qml/`), the bridges to the core (`bridges/`), the translations (`i18n/`) |
| `packages/nanoapp-core/` | Run control, workers and data. Standard library only, no Qt |
| `packages/nanoapp-sdk/` | What a plugin author imports. Standard library only, Python 3.11 and newer |
| `plugins/` | The plugins that ship with the repository: a simulated source meter and the transfer curve |
| `scripts/` | `translations.py` and `bridge_types.py`: regenerate the translations and the bridge types |
| `tests/` | Tests that cross packages, and the window's tests (drawn off-screen) |
| `specs/` | Constitution, tech stack, roadmap, and a spec and plan per milestone |

## Try it

The window is one frame: a side bar (the users, or inside a project its card and rows, then Settings, the language
and the colour scheme), a header with one title and one action, the cards of the projects, and a status line
with the keys that work now. It speaks English or Italian; each user keeps their own choice. The look (colours, sizes,
fonts, the reference picture) is specified in `specs/m4_1_look.html`; the sizes and colours live in one place,
`Theme.qml`. The font is Inter, or the system font (Settings, Font; Inter's licence is in `src/nanoapp/fonts/`).


```bash
uv run nanoapp
```


Keys, all shown in the status line when they apply: Enter opens the chosen project, the arrows move between the side bar
and the cards, Ctrl+F (or just typing) finds a project, a user or a command, `F3` goes to the find field, Ctrl+N makes a
project, Ctrl+U a user, Delete moves the chosen project or user to the trash (after asking; nothing is deleted), the Menu key
(or a right click, or the three dots) opens the menu of a card or a user, Esc goes back one step and Ctrl+, opens the
settings. Single keys never act while you type in a text field.
Inside a project the window shows the bench, specified in `specs/m5_bench.html`. Its header says whether the
bench is ready (or what it waits for) and offers the one next step: add an instrument, choose channels or connect.
The body has two parts: the instruments known to this PC (name, address, state, channels; the menu connects,
renames, re-addresses or removes one) and, for each role of the project, a card where you choose the channel, set
its safety limits, read it and set its value ("Set to"). A channel without limits can be used only after the
warning of ten seconds. Esc leaves the project: the outputs are first brought to zero, and if one cannot be, you
choose between trying again and leaving anyway. Keys that work there, all shown in the status line: Ctrl+I adds
an instrument (it searches for the connected ones), Enter connects the chosen instrument or opens its menu,
Delete removes it (after asking), Tab walks the channel cards, Enter applies a limit or a value and Esc undoes
what is typed. The simulated source meter (for training, and for trying an experiment before touching a sample)
is off until you turn it on: Settings, Simulated instruments, or the button on the empty bench; it is always
tagged Simulated.

`uv run nanoapp --check` opens the window once and closes it, to see that it loads. To see the screens without
opening it, draw them off-screen into pictures, one per view, colour scheme and language:

```bash
uv run python -m nanoapp.shots pictures
```

The command line of the core lists the plugins, connects the instruments of a bench and runs an experiment.
Ctrl+C stops a run and brings the instruments to their safe state.

```bash
uv run python -m nanoapp_core plugins
```

```bash
uv run python -m nanoapp_core bench bench.example.toml
```

```bash
uv run python -m nanoapp_core run transfer-curve --bench bench.example.toml
```

With `--data`, the run is saved as a folder of its own (`run.json`, `points.parquet`, `log.jsonl`) under
`<data>/<user>/<project>/`, and a CSV and a PNG are written to its `exports/`:

```bash
uv run python -m nanoapp_core run transfer-curve --bench bench.example.toml --data runs --user Giulio --project FETs
```

```bash
uv run python -m nanoapp_core runs --data runs
```

The same bench as the window uses, instead of one `--bench` file, is composed from this PC's instruments and the
project's channels and limits. `run … --data DIR --user U --project G [--settings DIR]` runs an experiment on it, and
`bench --data DIR --user U --project G [--settings DIR]` connects it and shows it:


```bash
uv run python -m nanoapp_core run transfer-curve --data runs --user Giulio --project FETs --settings ~/nanoapp-settings
```

```bash
uv run python -m nanoapp_core bench --data runs --user Giulio --project FETs
```


The window keeps `instruments.toml` in the settings folder (beside `settings.json`, the system's folder for
NanoApp, which `--settings` replaces) and each project's `bench.toml` in the project's folder, `<data>/<user>/<project>/`.
The window looks for plugins in `plugins/` of the checkout and in `plugins/` of the settings folder; the command
line looks only in `./plugins` (the current folder) unless `--plugins DIR` names others (repeatable), so a plugin
kept in the settings folder is found by the window and not by the command line unless you pass that folder.

`show <run folder>` prints a run's record, first points and log; `export <run folder> --to csv|feather|png`
writes its files again.

The run goes through separate worker processes on a simulated instrument; nothing real is touched.
