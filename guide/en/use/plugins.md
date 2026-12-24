# Plugins in Settings

Every instrument model, experiment and analysis in NanoApp comes from a plugin. **Plugins**{.ui} in [Settings](settings.md#settings)
(<kbd>Ctrl ,</kbd>) lists each plugin NanoApp knows, where it comes from and whether it is ready, and adds, updates, hides and
removes them. **New plugin…**{.ui} starts one of your own from an
example: see [A plugin is a folder](../write/index.md#new).

![The Plugins page of Settings](../assets/pictures/settings-plugins.png)

## Why a plugin is prepared {#environments}

A plugin runs in an environment of its own, built from its lock file, and its code runs in a separate worker process that talks
to NanoApp. Two plugins never disturb each other, and the computer's Python is never touched. The first use builds the
environment, which is why a plugin is **prepared** before it works, and why the first time needs the network.

Your own plugins (those in your plugins folder or added from a folder) are read once: when NanoApp opens, and when you create
or add one. Reading takes a copy of the folder, and forms, runs and instruments use that copy until NanoApp is closed. **After
an edit, close NanoApp and open it again.** In your folder NanoApp writes one file only, `uv.lock`, when it is missing or
no longer fits.

```mermaid
flowchart LR
  P["Plugin folder"] -->|Read once| C["Copy"] --> E["Own environment"]
  E --> W["Worker process"]
  W --> A["NanoApp"]
```

??? note "Details: where the copies and environments are"
    - Your own plugins: folders of NanoApp's own in the computer's local data, not inside your folder. A `.venv` there is
      yours, made by `uv` when you type `uv` commands; NanoApp leaves it alone.
    - A plugin from Git: a `.venv` folder inside the plugin's folder.
    - A plugin that ships with the app: a folder of NanoApp's own, so the installation is never written to:
      `%LOCALAPPDATA%\NanoApp\envs` on Windows, `~/Library/Application Support/NanoApp/envs` on macOS,
      `~/.local/share/nanoapp/envs` on Linux. In a zip the environments are inside the zip (see
      [The zip](install.md#zip)), already prepared.

    Copies are deleted when NanoApp closes.

## Read the list {#list}

The first line counts the plugins. Each plugin has a row: its name, a line saying where it comes from, and a dot with a word
for its state. The line gives the source, then the version, and the systems when the plugin names fewer than all three.

| Source | Meaning |
|---|---|
| **With NanoApp**{.ui} | Ships with the app: the transfer curve, the output curve, the gate–drain map, the FET analyses, the simulated source meter, the simulated lock-in and the simulated cryostat. Read-only, updated with the app. Can be hidden, not removed. |
| **Git**{.ui} | Added from a Git address. NanoApp keeps a copy in the plugins folder and shows the tag or branch. |
| **Folder**{.ui} | Added from a folder. It stays where it is, so its author can edit it there; an edit counts when NanoApp is opened again. The row shows the path. |
| **Your plugins folder**{.ui} | In the `plugins` folder of NanoApp's settings folder: made with **New plugin…**{.ui}, or put there by hand. |
| **In the checkout**{.ui} | Only when NanoApp runs from a copy of its repository: the plugins of that copy. |

| State | Meaning | What to do |
|---|---|---|
| **Ready**{.ui} | Experiments and instruments can be used. | |
| **Reading…**{.ui} or **Preparing…**{.ui} | NanoApp is reading the plugin, or fetching what it needs. | Wait. |
| **To prepare**{.ui} | Not built yet: a plugin from Git or one that ships with the app, or a folder you put in your plugins folder by hand. | Open one of its experiments, or **Prepare again**{.ui}. |
| **Could not be prepared**{.ui} | The build failed, or there was no network; the line under the row says why. See [A plugin cannot be prepared](problems.md#not-prepared). | **Prepare again**{.ui}. |
| **Its code has a mistake**{.ui} | The line under the row gives the file and the line. A file that does not finish loading in 60 seconds counts too. | Correct the file, then **Prepare again**{.ui}. |
| **Its manifest cannot be read**{.ui} | The plugin's `pyproject.toml` has a mistake; the line under the row says where. | Correct it, then **Prepare again**{.ui}. |
| SDK too old | The row shows the two lines to put in `pyproject.toml`, with **Copy**{.ui}. | Paste them in, then **Prepare again**{.ui}. |
| Too big | More than 2,000 files and folders, or 20 MB. | Move the data out of the folder, or give it to the experiment as a file, then **Prepare again**{.ui}. |
| **Not made for Linux** (or **Windows**, **macOS**) | The plugin says it was made for other systems. It stays in the list and may not work here. | |
| **Not generated**{.ui} | A plugin from Git whose manifest lacks something its code declares. | Its author runs `python -m nanoapp_sdk sync`. |
| **Ignored: same name as another**{.ui} | Another folder already provides a plugin of this name; the line under the row names it. | |
| **Cannot be used**{.ui} | Another problem; the line under the row says it. | |

![Plugin rows in different states, each with its next step](../assets/pictures/plugin-rows.png)

**Prepare again**{.ui} is offered for a plugin that could not be read. One that was read keeps its code until NanoApp is opened
again, also when you move or delete its files.

A plugin with an update out shows **update: v0.3.0** (its newest tag) and an **Update**{.ui} button.

## Make a new plugin {#new}

Press **New plugin…**{.ui}. Choose one of the three examples (an experiment, an instrument driver, an analysis), type a name and press
**Create**{.ui}. NanoApp makes a folder in your plugins folder and prepares it; its row says **Preparing…**{.ui}, then
**Ready**{.ui}. **Show folder**{.ui} opens it. A driver made while the instruments are open is listed after **Refresh**{.ui} on
its row. See [Writing a plugin](../write/index.md).

## Add from a folder {#add-folder}

Press **Add from a folder…**{.ui} and choose the plugin's folder in **Choose the plugin’s folder**{.ui}. The folder must hold a plugin:
a `pyproject.toml` with a `[tool.nanoapp]` table; if not, NanoApp says so and adds nothing. The folder stays where it is: edit
it there, then close NanoApp and open it again.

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
- **Prepare again**{.ui}: for **To prepare**, **Could not be prepared**, or an environment that broke, of a plugin from Git or one
  that ships with the app. A plugin of yours that could not be read has the button on its row instead.
- **Hide**{.ui} and **Show**{.ui}: for a plugin that ships with the app. A hidden plugin stays out of the experiments and instruments
  that can be added; the row says **Hidden**{.ui}.
- **Remove**{.ui}: for a plugin from Git, and for one in your plugins folder. It asks first, then the plugin leaves the list and its
  folder, with your code, goes to the trash. Add the folder again to have it read anew. Where your
  plugins folder only holds a link, the link goes and the folder it leads to stays.
- **Forget**{.ui}: for a plugin from a folder. It leaves the list; the folder is not touched.

## Look for updates {#updates}

**Look for updates**{.ui} asks every Git plugin whether a newer tag exists. The page says how many can be updated, or
**Every plugin from Git is up to date.** A plugin with an update shows **update: <version>** and **Update**{.ui}. **Update**{.ui} puts the new version in the place of the plugin's folder, and the old folder goes to the Trash. If you changed or added files in that folder, **Update**{.ui} changes nothing and names them; files that the plugin tells Git to ignore go to the Trash with the folder.

## While a run uses a plugin {#in-use}

A plugin that a run, the queue, an analysis or an instrument is using is not changed: updating or removing it says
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
