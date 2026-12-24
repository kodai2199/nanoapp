# Plugins in Settings

Every instrument model, experiment and analysis in NanoApp comes from a plugin. **Plugins**{.ui} in [Settings](settings.md#settings)
(<kbd>Ctrl ,</kbd>) lists each plugin NanoApp knows, where it comes from and whether it is ready, and adds, updates, hides and
removes them. To write one, see [A plugin is a folder](../write/index.md#folder).

![The Plugins page of Settings](../assets/pictures/settings-plugins.png)

## Why a plugin is prepared {#environments}

A plugin runs in an environment of its own, built from its lock file, and its code runs in a separate worker process that talks
to NanoApp. Two plugins never disturb each other, and the computer's Python is never touched. The first use builds the
environment, which is why a plugin is **prepared** before it works, and why the first time needs the network.

```mermaid
flowchart LR
  P["Plugin folder"] -->|Prepare| E["Own environment"]
  E --> W["Worker process"]
  W --> A["NanoApp"]
```

??? note "Details: where the environments live"
    - A plugin from a folder, from Git or from the plugins folder: a `.venv` folder inside the plugin's folder.
    - A plugin that ships with the app: a folder of NanoApp's own, so the installation is never written to:
      `%LOCALAPPDATA%\NanoApp\envs` on Windows, `~/Library/Application Support/NanoApp/envs` on macOS,
      `~/.local/share/nanoapp/envs` on Linux. In a zip the environments are inside the zip (see
      [The zip](install.md#zip)), already prepared.

    If an environment is lost or broken, **Prepare again**{.ui} builds it again.

## Read the list {#list}

The first line counts the plugins. Each plugin has a row: its name, a line saying where it comes from, and a dot with a word
for its state. The line gives the source, then the version, and the systems when the plugin names fewer than all three.

| Source | Meaning |
|---|---|
| **With NanoApp**{.ui} | Ships with the app: the transfer curve, the output curve, the gate–drain map, the FET analyses, the simulated source meter, the simulated lock-in and the simulated cryostat. Read-only, updated with the app. Can be hidden, not removed. |
| **Git**{.ui} | Added from a Git address. NanoApp keeps a copy in the plugins folder and shows the tag or branch. |
| **Folder**{.ui} | Added from a folder, used where it is, so its author can edit it in place. The row shows the path. |
| **Your plugins folder**{.ui} | Put by hand in the `plugins` folder of NanoApp's settings folder. |
| **In the checkout**{.ui} | Only when NanoApp runs from a copy of its repository: the plugins of that copy. |

| State | Meaning |
|---|---|
| **Ready**{.ui} | The environment is built; experiments and instruments can be used. |
| **To prepare**{.ui} | Not built yet. **Prepare again**{.ui} in its menu builds it, and so does opening one of its experiments (the card says **Preparing…**{.ui}). |
| **Could not be prepared**{.ui} | The build failed; the line under the row says why. See [A plugin cannot be prepared](problems.md#not-prepared). |
| **Not made for Linux** (or **Windows**, **macOS**) | The plugin says it was made for other systems. It stays in the list and may not work here. |
| **Its manifest cannot be read**{.ui} | The plugin's `pyproject.toml` has a mistake; the line under the row is what the manifest reader said, quoted. |
| **Not generated**{.ui} | The manifest lacks something the code declares; the line under the row says what, and to run `python -m nanoapp_sdk sync` in the folder. |
| **Ignored: same name as another**{.ui} | Another folder already provides a plugin of this name; the line under the row names it. |
| **Cannot be used**{.ui} | Another problem; the line under the row says it. |

A plugin with an update out shows **update: v0.3.0** (its newest tag) and an **Update**{.ui} button.

## Add from a folder {#add-folder}

Press **Add from a folder…**{.ui} and choose the plugin's folder in **Choose the plugin’s folder**{.ui}. The folder must hold a plugin:
a `pyproject.toml` with a `[tool.nanoapp]` table; if not, NanoApp says so and adds nothing. The folder is not copied: edit it
to change the plugin.

## Add from Git {#add-git}

Press **Add from Git…**{.ui}. **Add a plugin from Git**{.ui} asks for an **Address**{.ui} (a repository, on GitHub for example)
and, optionally, **Tag or branch (optional)**{.ui}. With both empty, NanoApp takes the newest tag. It copies the repository into
the plugins folder.

Git must be installed; if it is not, NanoApp says so and the [Doctor](settings.md#doctor) says where to get it. To choose from a list instead of typing an address, see [Browse](#browse).

## Browse the list of plugins {#browse}

Press **Browse…**{.ui} to see the plugins the NanoApp project lists, and install one without knowing its address. **Browse plugins**{.ui}
names each one, says in a word whether it is **First party**{.ui} (made with NanoApp) or **Community**{.ui} (made by someone else), and
describes it in a line.

![The Browse plugins dialog: a first-party plugin to install, one installed, one community plugin with its warning, one for a newer NanoApp](../assets/pictures/settings-browse.png)

| What the row shows | Meaning |
|---|---|
| **Install**{.ui} | Not on this computer yet. The button does what **Add from Git…**{.ui} does with the newest tag, and shows the same progress and the same refusals. |
| **Installed**{.ui} | A plugin of that name is already in the list of Plugins. |
| **Built in**{.ui} | It ships with NanoApp. Nothing to install; if its row says **Hidden**{.ui}, **Show**{.ui} in [the menu](#menu) brings it back. |
| **Needs NanoApp 0.2.0** | It asks for a newer NanoApp than this one. Update NanoApp first (see [Updates](settings.md#updates)); there is no button. |

A **Community**{.ui} plugin has a line above **Install**{.ui}: "Its code runs on this computer with your rights. Install it only if you
trust its author." A plugin is code, and it runs with the same rights as you. Read what it does, or ask its author, before you press
**Install**{.ui}. A **First party**{.ui} plugin has no such line.

The line at the top says where the list comes from. NanoApp reads it from the project once a day, at most: the first time **Browse…**{.ui} is
opened on a day it asks, and says "List from 14 Dec". With no connection it shows the copy it kept, "List from 9 Dec, offline", and
when it has none the one that came with this version, "List that came with this version, offline".

## Use the menu of a plugin {#menu}

The three dots on a row (or right click, or the menu key) open its menu, which offers what fits the source:

- **Show folder**{.ui}: opens the plugin's folder in the file manager. Always.
- **Update**{.ui}: for a plugin from Git. Takes the newest tag, or the head of the branch.
- **Prepare again**{.ui}: builds the environment again. For **To prepare**, **Could not be prepared**, or an environment that broke.
- **Hide**{.ui} and **Show**{.ui}: for a plugin that ships with the app. A hidden plugin stays out of the experiments and instruments
  that can be added; the row says **Hidden**{.ui}.
- **Remove**{.ui}: for a plugin from Git. It leaves the list and its folder goes to the trash.
- **Forget**{.ui}: for a plugin from a folder. It leaves the list; the folder is not touched.

## Look for updates {#updates}

**Look for updates**{.ui} asks every Git plugin whether a newer tag exists. The page says how many can be updated, or
**Every plugin from Git is up to date.** A plugin with an update shows **update: <version>** and **Update**{.ui}.

## While a run uses a plugin {#in-use}

A plugin that a run, the queue, an analysis or an instrument is using is not changed: updating, removing or preparing it again says
**A run, the queue, an analysis or an instrument is using this plugin. Try again when it ends.** Likewise while something else is still being done: wait
until the busy sign stops.

??? note "Details: refusals and failures of the Plugins page"
    | NanoApp says | Cause |
    |---|---|
    | "That folder holds no NanoApp plugin: its pyproject.toml has no [tool.nanoapp] table." | The folder is not a plugin. |
    | "The plugin’s manifest cannot be read: %1" | A mistake in `pyproject.toml`; the reason follows. |
    | "That plugin is in the list already." | Added twice. |
    | "Git is not installed. Install it (the Health page says how), then try again." | Git is missing. |
    | "uv is not installed, and NanoApp needs it to prepare a plugin. The Health page says how to install it." | uv is missing. |
    | "A plugin that comes with NanoApp cannot be removed. Hide it instead." | **Remove**{.ui} on a shipped plugin. |

    The rest are in [A plugin cannot be prepared](problems.md#not-prepared) and [Other problems](problems.md#other-problems).
