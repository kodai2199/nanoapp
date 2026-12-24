# A plugin is a folder

Everything the app measures with, and everything it runs, comes from plugins. This half of the
guide shows how to write one. A little Python is enough: functions, arguments, a `for` loop. The SDK,
the small library the plugin imports, handles threads, protocols and the app.

!!! abstract "At a glance"
    - Start from **New plugin…**{.ui} in **Settings**{.ui}, **Plugins**{.ui}. NanoApp writes the folder; you edit it.
    - A plugin is a folder. It declares **experiments**, **drivers** and **analyses**.
    - The app reads each plugin when it opens and when you add it. After an edit, close NanoApp and open it again.
    - The app runs the plugin's code in a separate program of its own, so a crash stays there.

## Start from an example {#new}

Press **New plugin…**{.ui}, choose one of three examples, type a name and press **Create**{.ui}:

| Example | What it is | Read |
|---|---|---|
| **IV curve** | An experiment: sets a voltage, reads the current, repeats. | [Your first experiment](first-experiment.md) |
| **Pretend meter** | An instrument driver with no cable. Replace one class to drive yours. | [A driver](driver.md) |
| **Peak current** | An analysis: the largest current of each IV curve. | [Writing an analysis](analysis.md) |

The three work as they are. Copy and change them freely: they are MIT licensed, so your plugin may take
any licence.

In a terminal, `nanoapp new` lists the examples, and `nanoapp new iv-curve "Diode test"` makes one
([The nanoapp command](../use/install.md#command)):

```sh
nanoapp new
```

## How the app runs a plugin {#running}

The app takes one copy of your plugin when it opens, or when you create or add it. Everything runs from that
copy until you close the app, so an edit changes nothing until you open it again. The files in your folder
stay yours: the app writes only `uv.lock` there.

The first time, the app prepares what the plugin needs (the SDK, a Python, your libraries), which takes the
network. It then starts a **worker**, a separate program that loads your code. A plugin needs nothing the app
has installed, and what it installs reaches neither the app nor another plugin. The SDK, the small library
the plugin imports, runs on Python 3.11 and newer.

```mermaid
flowchart LR
  F["Plugin folder"]:::plugin --> C["Copy, read once"]:::plugin --> W["Worker"]:::plugin
  W <--> A["App"]
  classDef plugin fill:#8b3fd926,stroke:#8b3fd9
```

## What a plugin offers {#offers}

`entries` in `pyproject.toml` lists what a plugin offers, and each entry is one of three things:

- An **experiment**: a function that sets, waits and reads, and emits points
  ([your first experiment](first-experiment.md)).
- A **driver**: a class that teaches the app to talk to an instrument model ([a driver](driver.md)).
- An **analysis**: a function that reads finished runs and returns a figure or a fit ([analyses](analysis.md)).

An experiment never names an instrument. It declares **roles**, each of a **kind** such as
`SourceMeter`. A driver says which kinds each channel of its instrument plays. In the experiment's form
the user gives each role a channel that plays its kind, so one experiment runs on any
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

| File | What it is |
|---|---|
| `pyproject.toml` | Name, what it needs (Python, the SDK, libraries) and what it offers. |
| `iv_curve.py` | The code; `pretend_meter.py` or `peak_current.py` in the other examples. |
| `test_iv_curve.py` | The tests; they need no app and no instrument ([testing](testing.md)). |
| `uv.lock` | Written by the app: the exact version of every package. |
| `strings.toml` | Optional: the translations ([labels in languages](languages.md#strings)). |

`pyproject.toml` has two special parts.

- The `[tool.nanoapp]` table has a line `entries`, written by hand. Each entry is `module:object`: the
  file name without `.py`, a colon, the name of the function or class.
- Below it, between `# >>> nanoapp` and `# <<< nanoapp`, sits the **generated part**: every parameter,
  column and role, so the form can be shown without running the code. Do not edit it.

The app keeps its own generated part up to date and does not write the one in your folder. After changing a
name, a unit, a limit or a label, run `uv run python -m nanoapp_sdk sync` in the plugin folder **before you
share the plugin through Git, before `nanoapp run` and before the plugin's tests**. A plugin without it is
refused there, with a message that names this command.

`[tool.nanoapp]` has two optional keys. `systems` lists where the plugin works, from `"windows"`,
`"linux"` and `"macos"` (all three when absent). `requires` lists software needed outside Python,
such as a vendor driver: each item has a `name` and optionally a `why` and a `url`, which the app
shows to whoever sets up the instrument. A misspelt key is refused.

A library your code imports is added by typing `uv add NAME` in the plugin folder.

To share a plugin, keep it in a Git repository with `pyproject.toml` and `uv.lock` at the top and
tag each release (`v0.2.1`). Others add it with **Add from Git…**{.ui}, and **Update**{.ui} takes
the newest tag (see [Plugins in Settings](../use/plugins.md)).

### Install uv {#uv}

The app brings what it needs to prepare a plugin. To type the `uv` commands of this guide yourself you need
`uv`: the one-line install of NanoApp provides it (see [Install and update](../use/install.md)); otherwise
install it once from [the uv installation page](https://docs.astral.sh/uv/getting-started/installation/).
Check in a new terminal:

```sh
uv --version
```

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
  Windows. **New plugin…**{.ui} puts plugins here; the app makes the folder.
- `plugins` next to the app's own `src` folder, when the app runs from a copy of its repository.
  Only first-party plugins use it.

A plugin can also stay where it is: **Settings**{.ui}, **Plugins**{.ui}, **Add from a folder…**{.ui}.

The **Experiments**{.ui} screen shows the folders under **Plugins are looked for in**{.ui}, as
links; **Open folder**{.ui} opens one in the file manager. A folder you put there by hand is read when the
app is opened again, or at **Refresh**{.ui}.

Next: [your first experiment](first-experiment.md).
