# A plugin is a folder

Everything the app measures with, and everything it runs, comes from plugins. This half of the
guide shows how to write one. A little Python is enough: functions, arguments, a `for` loop. The SDK,
the small library the plugin imports, handles threads, protocols and the app.

!!! abstract "At a glance"
    - A plugin is a folder with a `pyproject.toml`, a `uv.lock` and its own environment.
    - It declares **experiments**, **drivers** and **analyses**; the app reads the list from a generated manifest.
    - The app runs the plugin's code in a separate worker process and never imports it.
    - The app looks for plugins in the `plugins` folder of its settings folder; **Add from a folder…**{.ui} adds one from anywhere.

## How the app runs a plugin {#running}

A plugin is a small Python project of its own. The app builds its environment from `pyproject.toml`
and `uv.lock`, then starts a **worker**: a Python process inside that environment that loads the
plugin's code. App and worker exchange short messages over the worker's pipes (one JSON object per
line); that protocol is the SDK's business, not the plugin's.

```mermaid
flowchart LR
  F["Plugin folder"]:::plugin --> E["Environment (.venv)"]:::plugin --> W["Worker process"]:::plugin
  W <--> A["App"]
  classDef plugin fill:#8b3fd926,stroke:#8b3fd9
```

Consequences: a plugin needs nothing the app has installed, and nothing it installs reaches the app
or another plugin. A crash or a hung instrument call stays in the worker. The SDK is the only
package the plugin must bring along, and it runs on Python 3.11 and newer.

## What a plugin offers {#offers}

`entries` in `pyproject.toml` lists what a plugin offers, and each entry is one of three things:

- An **experiment**: a function that sets, waits and reads, and emits points
  ([your first experiment](first-experiment.md)).
- A **driver**: a class that teaches the app to talk to an instrument model ([a driver](driver.md)).
- An **analysis**: a function that reads finished runs and returns a figure or a fit ([analyses](analysis.md)).

An experiment never names an instrument. It declares **roles**, each of a **kind** such as
`SourceMeter`. A driver says which kinds each channel of its instrument plays. On the **Instruments**{.ui}
screen the user gives each role a channel that plays its kind, so one experiment runs on any
instrument with the right channels ([roles](roles.md)).

```mermaid
flowchart LR
  EX["Experiment"]:::plugin --> R["Role · SourceMeter"]:::project
  DR["Driver"]:::plugin --> CH["Channel · plays SourceMeter"]:::hw
  CH -- "instruments" --> R
  classDef hw fill:#12926a26,stroke:#12926a
  classDef plugin fill:#8b3fd926,stroke:#8b3fd9
  classDef project fill:#2563eb1f,stroke:#2563eb
```

## What is in the folder {#folder}

The IV curve of this guide ends up with five files; the first experiment needs the first two, and `uv.lock`:

| File | What it is |
|---|---|
| `pyproject.toml` | Name, Python and SDK it needs, and what it offers. |
| `iv_curve.py` | The experiment. |
| `test_iv_curve.py` | The tests; they need no app and no instrument ([testing](testing.md)). |
| `strings.toml` | The translations, one table per language ([labels in languages](languages.md#strings)). |
| `uv.lock` | Written by `uv`: the exact version of every package. |

`pyproject.toml` has two special parts.

- The `[tool.nanoapp]` table has a line `entries`, written by hand. Each entry is `module:object`: the
  file name without `.py`, a colon, the name of the function or class.
- Below it, between `# >>> nanoapp` and `# <<< nanoapp`, sits the **manifest**: every parameter,
  column and role of the plugin, so the app can show the form without running the code. It is
  generated. `python -m nanoapp_sdk sync` writes it; run it again after changing a name, a unit, a
  limit or a label.

`[tool.nanoapp]` has two optional keys. `systems` lists where the plugin works, from `"windows"`,
`"linux"` and `"macos"` (all three when absent). `requires` lists software needed outside Python,
such as a vendor driver: each item has a `name` and optionally a `why` and a `url`, which the app
shows to whoever sets up the instrument. A misspelt key is refused.

The first time the app uses a plugin it builds `.venv` in the plugin folder from `uv.lock`, once,
showing that it is preparing the plugin. Without `uv.lock` it reports that the plugin cannot be
prepared; `uv sync` writes the file.

To share a plugin, keep it in a Git repository with `pyproject.toml` and `uv.lock` at the top and
tag each release (`v0.2.1`). Others add it with **Add from Git…**{.ui}, and **Update**{.ui} takes
the newest tag (see [Plugins in Settings](../use/plugins.md)).

### Install uv {#uv}

`uv` builds the environments, so the app needs it. The one-line install of NanoApp provides it (see
[Install and update](../use/install.md)); a computer where plugins are written needs it once, from
[the uv installation page](https://docs.astral.sh/uv/getting-started/installation/). Check in a new
terminal:

```sh
uv --version
```

The SDK is fetched from its repository on GitHub, as in [Your first experiment](first-experiment.md), and `uv`
runs `git` for that: install it from [the git download page](https://git-scm.com/downloads) and check
with `git --version`. Without git, take the SDK from a copy of the repository on your disk
([The SDK from a checkout](testing.md#sdk-checkout)).

### Python versions {#python}

`requires-python` in `pyproject.toml` names the oldest Python the plugin supports, for example
`">=3.11"`. `uv` finds a matching Python or downloads one. The lowest version that works makes the
plugin usable on older lab computers.

## Where the app looks {#where}

The app looks in folders called `plugins`. Each sub-folder with a `pyproject.toml` that has a
`[tool.nanoapp]` table is a plugin; names starting with a dot are skipped. A second plugin with the
same project name is ignored, and the app says why.

- `plugins` in the settings folder: `~/.config/nanoapp` on Linux (or `nanoapp` under an absolute
  `XDG_CONFIG_HOME`), `~/Library/Application Support/NanoApp` on macOS, `%APPDATA%\NanoApp` on
  Windows. Own plugins go here. A missing folder is skipped; create it.
- `plugins` next to the app's own `src` folder, when the app runs from a copy of its repository.
  Only first-party plugins use it.

A plugin can also stay where it is: **Settings**{.ui}, **Plugins**{.ui}, **Add from a folder…**{.ui}.
To copy one into the `plugins` folder instead, leave out `.venv` and keep `uv.lock` (see
[Sync, run, see it in the app](first-experiment.md#sync-run)).

The **Experiments**{.ui} screen shows the folders under **Plugins are looked for in**{.ui}, as
links; **Open folder**{.ui} opens one in the file manager. After adding or changing a plugin, press
**Refresh**{.ui}.

Next: [your first experiment](first-experiment.md).
