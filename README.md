<div align="center">

<img src="src/nanoapp/brand/mark.svg" width="72" alt="">

# NanoApp

**Lab measurements without the glue code.**<br>
A desktop app that drives your instruments, runs your experiments and keeps every result.

[![CI](https://github.com/kodai2199/nanoapp/actions/workflows/ci.yml/badge.svg)](https://github.com/kodai2199/nanoapp/actions/workflows/ci.yml)
[![Release](https://img.shields.io/github/v/release/kodai2199/nanoapp)](https://github.com/kodai2199/nanoapp/releases/latest)
[![Guide](https://img.shields.io/badge/guide-EN%20%C2%B7%20IT-2563eb)](https://kodai2199.github.io/nanoapp/)
[![License: GPL v3](https://img.shields.io/badge/license-GPLv3-blue)](LICENSE)

[Guide](https://kodai2199.github.io/nanoapp/) ·
[Install](#quick-start) ·
[Write a plugin](#write-your-own-plugin) ·
[Contribute](#contributing)

<picture>
  <source media="(prefers-color-scheme: dark)" srcset=".github/readme/run-dark.png">
  <img src=".github/readme/run-light.png" width="840" alt="NanoApp after a transfer curve: the parameters on the left, the curves of Ids and Ig against Vg on the right">
</picture>

</div>

## Why NanoApp

- **Experiments are plain Python.** One decorated function: set, wait, read, emit a point. The app builds the
  form, draws the curves and stores the data.
- **Safe by default.** Channels carry safety limits and NanoApp refuses an experiment that asks for more;
  outputs go back to zero when a run ends, however it ends.
- **Nothing gets lost.** Each run is kept with its parameters, instruments settings and log, ready to export as CSV or PNG.
- **Plugins stay apart.** Instruments, experiments and analyses run in their own environments and processes,
  so one plugin cannot break another, or the app.
- **Keyboard first**, light and dark, in English and Italian.

## Quick start

Install with one line. It brings its own Python, needs no administrator rights and adds an icon. Run it again
to update.

**Windows** (PowerShell)

```powershell
powershell -ExecutionPolicy ByPass -c "irm https://raw.githubusercontent.com/kodai2199/nanoapp/master/install.ps1 | iex"
```

**macOS and Linux**

```sh
curl -LsSf https://raw.githubusercontent.com/kodai2199/nanoapp/master/install.sh | sh
```

No instrument at hand? Turn on **Settings → Simulated instruments** and try a whole experiment on a simulated
source meter.

<details>
<summary>Other ways to install: installers, portable zips, AppImage, winget, Homebrew, AUR</summary>

| | Windows | macOS | Linux |
|---|---|---|---|
| Installer | `NanoApp-Setup.exe` | `Install-NanoApp-macos.zip` | `install-nanoapp.sh` |
| Portable, works offline | `…-windows.zip` | `…-macos.zip` | `…-linux.zip`, `…-x86_64.AppImage` |
| Package manager | `winget install kodai2199.NanoApp` | `brew install kodai2199/nanoapp/nanoapp` | AUR: `nanoapp-bin` |

The files are on the [release page](https://github.com/kodai2199/nanoapp/releases/latest). They are not signed yet,
so Windows and macOS ask for confirmation the first time.
[Install and update](https://kodai2199.github.io/nanoapp/en/latest/use/install.html) covers each one, updating and
uninstalling.

</details>

## Write your own plugin

A plugin is a folder with a `pyproject.toml` and a Python file. This is a complete experiment:

```python
from nanoapp_sdk import Column, Param, experiment, kinds


@experiment(name="IV curve", columns={"v": Column("V"), "i": Column("A")}, plots=[("v", "i")])
def iv_curve(run, smu: kinds.SourceMeter, stop: float = Param(1.0, unit="V"), points: int = Param(21, min=2)):
    for n in range(points):
        volts = stop * n / (points - 1)
        smu.set_voltage(volts)
        run.emit(v=volts, i=smu.measure_current())
        run.progress(n + 1, points)
```

Try it on a simulated instrument before the app ever sees it:

```sh
uv run python -m nanoapp_sdk sync    # write the manifest the app reads
uv run python -m nanoapp_sdk run     # run it on the SDK's simulated source meter
```

Then add it in **Settings → Plugins → Add from a folder…**. [Your first experiment](https://kodai2199.github.io/nanoapp/en/latest/write/first-experiment.html)
walks through it step by step; the guide also covers drivers, analyses, forms, translations and testing, with an
[SDK reference](https://kodai2199.github.io/nanoapp/en/master/write/api.html).

## Help

- **In the app:** <kbd>F1</kbd> opens Help: the keys of the screen you are on, and the full guide offline.
- **Online:** the [guide](https://kodai2199.github.io/nanoapp/), in English and
  [Italian](https://kodai2199.github.io/nanoapp/it/latest/). Start with
  [When something goes wrong](https://kodai2199.github.io/nanoapp/en/latest/use/problems.html) if you are stuck.
- **Found a bug or missing a feature?** [Open an issue](https://github.com/kodai2199/nanoapp/issues).

## Contributing

You need [uv](https://docs.astral.sh/uv/); it fetches Python by itself.

```sh
git clone https://github.com/kodai2199/nanoapp.git
cd nanoapp
uv sync --python 3.14
uv run nanoapp           # start the app from the checkout
uv run pytest --quick    # the fast tests
```

The design is written down in [`specs/`](specs/) before any code.
[Working on NanoApp](https://kodai2199.github.io/nanoapp/en/master/contribute/index.html) has the rest: what lives
where, the generated files to refresh, linting the QML, the test rules and how to write the guide.

## License

[GPL-3.0-or-later](LICENSE).
