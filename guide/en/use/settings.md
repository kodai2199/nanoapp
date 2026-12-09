# Settings and languages

## Settings {#settings}

!!! abstract "At a glance"
    **Settings**{.ui} (<kbd>Ctrl ,</kbd>) opens a sheet with five sections: **General**{.ui}, **Data folder**{.ui}, **Plugins**{.ui},
    **Doctor**{.ui} and **Updates**{.ui}. A choice applies at once; nothing is saved by hand. Some settings belong to the user
    who made them, some to the computer.

Open the sheet with **Settings**{.ui} in the side bar or <kbd>Ctrl ,</kbd>; close it with **Close**{.ui} or <kbd>Esc</kbd>.
<kbd>F1</kbd> on the sheet opens this page. The sections are chosen with the buttons at the top; the sheet opens on **General**{.ui}.

![The Settings sheet](../assets/pictures/settings.png)

### General {#general}

| Setting | What it does |
|---|---|
| **Language**{.ui} | The language of the app; see [Languages](#languages). |
| **Appearance**{.ui} | **System**{.ui} follows the computer; **Light**{.ui} and **Dark**{.ui} stay as chosen. Per user. |
| **When a project opens**{.ui} | The section a project opens on: **Overview**{.ui}, **Bench**{.ui}, **Experiments**{.ui}, **Runs**{.ui} or **The section I left**{.ui}. Per user. |
| **Font**{.ui} | **Inter**{.ui} ships with NanoApp and looks the same everywhere; **System**{.ui} uses the computer's. |
| **Simulated instruments**{.ui} | **On**{.ui} lets the bench add the simulated source meter, to train or to try an experiment before touching a sample. Everything made with it is tagged **Simulated**{.ui}. **Off**{.ui} hides it. |
| **After each run also write**{.ui} | **CSV**{.ui} and **PNG**{.ui}, both on for a new user. When on, each run that ends gets that file in its `exports` folder. Per user. |
| **Queue**{.ui} | **Tell me when the queue holds or ends**{.ui}, on at first: a notification when the queue waits or ends (see [When you are away from the window](run.md#queue-tells)). Off, the window title and the taskbar still change. |

??? note "Details: opening section, theme switch, simulated instruments"
    - **The section I left**{.ui} is the section you were in when you last left a project, while NanoApp stays open; after a restart
      the project opens on the Overview. The same choice is in the side bar: right click **Bench**{.ui}, **Experiments**{.ui} or
      **Runs**{.ui} and choose **Open this when a project opens**{.ui}.
    - The sun and moon switch at the bottom of the side bar is a shortcut for **Light**{.ui} and **Dark**{.ui}; the finder
      (<kbd>Ctrl F</kbd>) has a command for each appearance.
    - **Simulated instruments** belongs to the computer, not to a user or a project. Changing it reopens the bench of an open
      project, after bringing any instrument that is away from zero volts to zero.

### Data folder {#data-folder}

The **Data folder**{.ui} section shows where NanoApp keeps users, projects and runs, as `<data folder>/<user>/<project>/<run folder>/`;
each run folder has an `exports` folder for exported files. By default it is a folder in the user's area.

- **Show folder**{.ui} opens it in the file manager.
- **Change…**{.ui} opens **Choose the data folder**{.ui}. NanoApp needs write permission there.
- **Use default**{.ui} goes back to the usual folder; it is off while that folder is in use.

A new folder starts with its own users and projects. The old one is neither copied nor moved: choose it again to see it. Changing
the folder with a project open closes the bench first, after bringing the outputs to zero.

??? note "Details: a folder that cannot be used"
    A warning on the start screen says so and offers **Settings**{.ui}. Until a folder that can be written to is chosen, users and
    projects cannot be made. See [When something goes wrong](problems.md#other-problems).

### Plugins {#plugins-section}

**Plugins**{.ui} lists the plugins NanoApp knows, where each comes from and whether it is ready, and adds, updates, hides and
removes them. See [Plugins in Settings](plugins.md).

### Doctor {#doctor}

**Doctor**{.ui} runs one check per line on what the computer needs for NanoApp and its plugins, and says what to do about each.
It runs when opened and again with **Check again**{.ui}. The first line gives the version and the system, for example
**NanoApp 0.7.0 · Windows**.

![The Doctor page](../assets/pictures/settings-doctor.png)

Each line has a mark, a word and a sentence. The word is always written, so the marks do not depend on colour.

??? note "Details: the marks and the checks"
    | Mark | Word | Meaning |
    |---|---|---|
    | ✓ | **Fine**{.ui} | Checked, all well. |
    | ! | **Warning**{.ui} | It works, but look: for example a plugin that does not say it was made for this system. |
    | ✗ | **Problem**{.ui} | Something is missing and a plugin or the app will not work without it. |
    | ? | **Look yourself**{.ui} | NanoApp cannot check it. The line says what to look at, with **Open the page**{.ui} when there is a page to read. |

    The lines check:

    - **uv**: installed, and its version. NanoApp builds the plugins' environments with it; if it is missing the line has
      **How to install it**{.ui}.
    - The **Data folder**, **Settings folder** and **Log folder**: that NanoApp can write in them.
    - Each plugin: whether its environment is ready, and whether it says it was made for this system.
    - What a plugin says it needs on the computer (a VISA driver, a vendor's software): a line to check by hand, with its page.
    - **Git**, when a plugin comes from Git, and whether GitHub can be reached. Only plugins from Git and the update check need them.

**Copy the report**{.ui} puts the Doctor on the clipboard as plain text, for a message to whoever helps. It holds the NanoApp version,
the system, each plugin with its origin and state, and every check with its details, folder paths included. It holds nothing from
the data: no user, project, run or value.

**Icons**{.ui} has **Make the icons**{.ui}: it makes the Start-menu entry, desktop icon or applications-menu entry that starts
NanoApp (see [The icons](install.md#icons)). A copy unpacked from a zip makes none, and says so.

### Updates {#updates}

**Updates**{.ui} shows the installed version, **NanoApp 0.7.0** for example, and the switch **Look for a new version once a day**{.ui},
on by default. NanoApp asks GitHub once a day, says nothing if it cannot answer, and never installs without a click. A line under
the switch says what is known: **Looking for a new version…**{.ui}, **NanoApp is up to date.**{.ui},
**Not looking for a new version.**{.ui} or **NanoApp 0.8.0 is out. You have 0.7.0.**

When a newer version is out, the page offers what suits the way NanoApp was installed:

| Installed with | The page shows |
|---|---|
| The one-line installer or the installer | **Update to 0.8.0**: NanoApp closes, installs and starts again. Off while a run goes or entries wait in the queue. |
| A zip or an AppImage | **Open the release page**{.ui}: download the new one and use it from then on. |
| winget, Homebrew or the AUR | **Update NanoApp with this command:**{.ui} and a command to copy. |

??? note "Details: when an update does not start or fails"
    A red line under the status says why. See [Update and uninstall problems](problems.md#update-problems) for each sentence, and
    [Install and update](install.md#updating) for the failure that puts the old version back.

**Help**{.ui} (the **?** button in the side bar) shows the version too.

## Languages {#languages}

NanoApp and this guide speak English and Italian. **Language**{.ui} in [General](#general) lists every language the app has, each in
its own name, and the whole window changes at once. The choice is kept per user.

The switch at the bottom of the side bar holds two languages, **EN**{.ui} and the last other one chosen (**IT**{.ui} before any
choice, or the first other language if there is no Italian). Choosing a language in Settings, or with the finder
(<kbd>Ctrl F</kbd>, then **Language: Italiano**), puts it on the switch. With three or more languages the switch still shows two; the
rest are in Settings.

**Open guide**{.ui} in **Help**{.ui} opens the guide in the app's language, in English if the guide lacks that language.
