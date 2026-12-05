# A plugin is a folder

Everything the app can measure with comes from plugins. An instrument model is a plugin. An
experiment is a plugin. This part of the guide shows you how to write one.

You need to know a little Python: functions, arguments, a `for` loop. You do not need to know
threads, Qt or how packages are built. The SDK, the small library you import, does that for you.

## What is in the folder {#folder}

A plugin is one folder. The folder is a small Python project of its own, with its own
environment. Nothing you install for it touches the app or another plugin.

The folder of the example in this guide, the IV curve, holds four things:

| File | What it is |
|---|---|
| `pyproject.toml` | The project file: its name, the Python it needs, the SDK it uses, and the list of things it offers. |
| `iv_curve.py` | Your code: the experiment. |
| `test_iv_curve.py` | Your tests. They run on your laptop, with no app and no instrument. |
| `uv.lock` | Written by `uv`: the exact versions of everything the plugin uses. |

Two things in `pyproject.toml` are special.

- The `[tool.nanoapp]` table has a line `entries`. It names what the plugin offers, as
  `module:object`: the file name without `.py`, a colon, and the name of the function or class.
  You write this line yourself.
- Below it, between a line that starts `# >>> nanoapp` and a line that starts `# <<< nanoapp`, is
  the **manifest**. It lists every parameter, column and instrument role of your experiment, so the
  app can show the form without running your code. You never write it. The command
  `python -m nanoapp_sdk sync` writes it from your code. After you change a name, a unit, a limit
  or a label in your code, run `sync` again.

Two more keys of `[tool.nanoapp]` are optional. `systems` lists the systems the plugin works on,
from `"windows"`, `"linux"` and `"macos"`; when you leave it out, all three are meant. `requires`
lists software the plugin needs outside Python, such as a driver for the instrument. Each item has
a `name` and, if you like, a `why` and a `url`; the app shows them to the person who sets up the
instrument. A misspelt key is refused.

You do not have to put the plugin in a `plugins` folder: **Settings**{.ui}, **Plugins**{.ui}, **Add from a folder…**{.ui} adds it where it is, and
**Add from Git…**{.ui} adds one from a repository (see [Plugins in Settings](../use/plugins.md)).
To share a plugin, keep it in a Git repository with `pyproject.toml` and `uv.lock` at the top, and tag each release (`v0.2.1`).
Others add it by its address, and **Update**{.ui} takes the newest tag.

The first time the app uses a plugin, it builds the plugin's environment: a `.venv` folder inside
the plugin folder, made from `pyproject.toml` and `uv.lock`. This takes a moment, once. The app
shows that it is preparing the plugin while it works. It needs `uv.lock` for this:
without that file it says the plugin cannot be prepared. `uv sync` in the plugin folder writes it,
and the next page shows when to run it.

### Install uv {#uv}

`uv` is the tool that makes the environment. The app uses it too, so it must be installed on the
computer where the app runs. The one-line install of NanoApp installs it for you (see [Install and update](../use/install.md)); this is for
the computer where you write plugins. Install it once, from [the uv installation page](https://docs.astral.sh/uv/getting-started/installation/),
then open a new terminal and check:

```sh
uv --version
```

### Python versions {#python}

The SDK runs on Python 3.11 and newer. Your plugin's `pyproject.toml` says which Python it needs in
`requires-python`, for example `">=3.11"`. `uv` finds a Python that fits, or downloads one, so you
do not have to install it yourself. Choose the oldest version you can: the plugin then also works
on a lab computer with an older Python.

## Where the app looks {#where}

The app looks for plugins in folders called `plugins`. Each plugin is a sub-folder of one of them:
the app opens every sub-folder that has a `pyproject.toml` with a `[tool.nanoapp]` table, and skips
names that start with a dot. Two plugins cannot have the same project name: the second one is
ignored, and the app says why.

The folders are:

- `plugins` inside the settings folder of the app. This is where you put your own plugins.
  The settings folder is `~/.config/nanoapp` on Linux, `~/Library/Application Support/NanoApp` on
  macOS and `%APPDATA%\NanoApp` on Windows. On Linux, when the environment variable
  `XDG_CONFIG_HOME` is set to an absolute path, the folder is `nanoapp` inside that path instead.
- `plugins` next to the app's own `src` folder, when you run the app from a copy of its repository.
  Only the first-party plugins use it.

A folder that does not exist yet is skipped. You make it yourself.

To put a plugin there, copy its folder without `.venv` and with `uv.lock`: see
[Sync, run, see it in the app](first-experiment.md#sync-run).

The app tells you where it looks. On the **Experiments**{.ui} screen, when it finds no plugin, it
says where experiments are put, and below the list it shows **Plugins are looked for in**{.ui} with
the folders as links. **Open folder**{.ui} opens one in your file manager. After you add or change a
plugin, press **Refresh**{.ui}: the app reads the folders again.

Next: [your first experiment](first-experiment.md).
