# Plugins in Settings

Every instrument and every experiment in NanoApp comes from a plugin. **Settings**{.ui} has a page for them: press
<kbd>Ctrl ,</kbd> and choose **Plugins**{.ui} (see [Settings](settings.md#settings)). It lists each plugin NanoApp knows,
says where it comes from and whether it is ready, and lets you add, update, hide and remove them. To write one, see
[A plugin is a folder](../write/index.md#folder).

![The Plugins page of Settings](../assets/pictures/settings-plugins.png)

## What the page shows {#list}

The first line counts the plugins. Under it each plugin has a row with its name, a line saying where it comes from, and a dot
with a word for its state.

The line says where the plugin comes from, then its version, and its systems when it names fewer than all three:

| Source | Meaning |
|---|---|
| **With NanoApp**{.ui} | A plugin that ships with the app: the transfer curve, the I-V curve, the simulated source meter and the simulated lock-in. It is read-only, and it updates when the app does. You can hide it, not remove it. |
| **Git**{.ui} | A plugin you added from a Git address. NanoApp keeps a copy of it in your plugins folder, and shows the tag or branch. |
| **Folder**{.ui} | A plugin you added from a folder. NanoApp uses the folder where it is, so its author can edit it in place. The row shows the path. |
| **Your plugins folder**{.ui} | A plugin you put yourself in the `plugins` folder of NanoApp's settings folder. |
| **In the checkout**{.ui} | Only when you run NanoApp from a copy of its repository: the plugins in that copy. |

The state is one of:

| State | Meaning |
|---|---|
| **Ready**{.ui} | Its environment is built; its experiments and instruments can be used. |
| **To prepare**{.ui} | Its environment is not built yet. Choose **Prepare again**{.ui} in its menu, or open an experiment of it: NanoApp builds it, and the card says **Preparing…**{.ui}. This needs the network the first time. |
| **Could not be prepared**{.ui} | The build failed. The line under the row says why (a lock file missing or out of date, for example). |
| **Not made for Linux** (or **Windows**, **macOS**) | The plugin says it was made for other systems. It stays in the list, and it may not work here. |
| **Its manifest cannot be read**{.ui} | The plugin's `pyproject.toml` has a mistake; the line under the row says which. |

A plugin whose update is out shows **update: v0.3.0** (its newest tag) and an **Update**{.ui} button.

## Add from a folder {#add-folder}

Press **Add from a folder…**{.ui}, choose the plugin's folder in the window **Choose the plugin’s folder**{.ui}, and it joins the list.
The folder must hold a plugin: a `pyproject.toml` with a `[tool.nanoapp]` table. If it does not, NanoApp says so and adds nothing.

NanoApp does not copy the folder; it uses it where it is. You change the plugin by editing the folder.

## Add from Git {#add-git}

Press **Add from Git…**{.ui}. A window, **Add a plugin from Git**{.ui}, asks for an **Address**{.ui} (a repository, for example one
on GitHub) and, if you want, a **Tag or branch (optional)**{.ui}. Press **Add**{.ui}. NanoApp copies the repository into your
plugins folder. With the tag and branch left empty it takes the newest tag.

This needs Git on the computer. If it is not there, NanoApp says so; [Doctor](settings.md#doctor) tells you where to get it.

## The menu of a plugin {#menu}

The three dots on a row (or a right click, or the menu key) open its menu. What it offers depends on where the plugin comes from:

- **Show folder**{.ui}: opens the plugin's folder in the file manager. Always.
- **Update**{.ui}: for a plugin from Git. Takes the newest tag (or the head of the branch).
- **Prepare again**{.ui}: builds its environment again. Use it when the state is **To prepare** or **Could not be prepared**, or
  when something broke the environment.
- **Hide**{.ui} and **Show**{.ui}: for a plugin that ships with the app. A hidden plugin stays out of the experiments and the
  instruments you can add; the row says **Hidden**{.ui}.
- **Remove**{.ui}: for a plugin from Git. It leaves the list and its folder goes to the trash, as the message says.
- **Forget**{.ui}: for a plugin from a folder. It leaves the list; its folder is not touched.

## Look for updates {#updates}

**Look for updates**{.ui} asks each Git plugin whether it has a newer tag. The page says how many can be updated, or **Every plugin
from Git is up to date.** A plugin with an update shows **update: <version>** and **Update**{.ui}.

## While a run uses a plugin {#in-use}

NanoApp does not change a plugin that a run or a queue is using. If you try (to update it, remove it, prepare it again), it
says **A run or queue is using this plugin. Try again when it ends.** The same goes when something else is still being done:
wait until the busy sign stops.

## Where the environments live {#environments}

Each plugin runs in an environment of its own, built from its lock file, so two plugins never disturb each other and your
computer's Python is never touched. Where it lives depends on the plugin:

- A plugin from a folder, from Git or from your plugins folder: a `.venv` folder inside the plugin's folder.
- A plugin that ships with the app: a folder of NanoApp's own, so the install itself is never written to: `%LOCALAPPDATA%\NanoApp\envs`
  on Windows, `~/Library/Application Support/NanoApp/envs` on macOS, `~/.local/share/nanoapp/envs` on Linux. In a zip the
  environments are inside the zip, already prepared.

If an environment is lost or broken, **Prepare again**{.ui} builds it again.
