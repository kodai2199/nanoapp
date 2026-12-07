# Settings and languages

## Settings {#settings}

Press **Settings**{.ui} in the side bar, or press <kbd>Ctrl ,</kbd>. A sheet opens over the window. A choice applies at once; there
is nothing to save. Press **Close**{.ui} (or <kbd>Esc</kbd>) when you are done. Pressing <kbd>F1</kbd> on this sheet opens the
guide at this page.

The sheet has five sections, chosen with the buttons at its top: **General**{.ui}, **Data folder**{.ui}, **Plugins**{.ui},
**Doctor**{.ui} and **Updates**{.ui}. It always opens on **General**{.ui}.

![The Settings sheet](../assets/pictures/settings.png)

### General {#general}

| Setting | What it does |
|---|---|
| **Language**{.ui} | The language of the app. See [Languages](#languages). |
| **Appearance**{.ui} | **System**{.ui} follows your computer; **Light**{.ui} and **Dark**{.ui} stay as chosen. Kept for each user. |
| **When a project opens**{.ui} | Where a project opens: **Overview**{.ui}, **Bench**{.ui}, **Experiments**{.ui}, **Runs**{.ui} or **The section I left**{.ui}, the one you were in when you last left a project, while NanoApp stays open (after a restart it opens on the Overview). The same choice is in the side bar: right click **Bench**{.ui}, **Experiments**{.ui} or **Runs**{.ui} and choose **Open this when a project opens**{.ui}. Kept for each user. |
| **Font**{.ui} | **Inter**{.ui} is the typeface that ships with NanoApp and looks the same on every computer. **System**{.ui} uses your computer's. |
| **Simulated instruments**{.ui} | **On**{.ui} lets you add the simulated source meter, for training and for trying an experiment before touching a sample. Everything made with it is tagged **Simulated**{.ui}. **Off**{.ui} hides it. |
| **After each run also write**{.ui} | Two switches, **CSV**{.ui} and **PNG**{.ui}, both on for a new user. When on, NanoApp writes that file by itself each time a run ends, into the run's `exports` folder. Kept for each user. |
| **Queue**{.ui} | **Tell me when the queue holds or ends**{.ui}, on at first. It sends a notification when the queue waits or ends (see [When you are away from the window](run.md#queue-tells)). Off, the window title and the taskbar still change. |

The sun and moon switch at the bottom of the side bar is a shortcut for **Light**{.ui} and **Dark**{.ui}. The finder (<kbd>Ctrl K</kbd>) also
has commands for all three appearances.

**Simulated instruments** belongs to the computer, not to one user or one project. Changing it reopens the bench of an open project.
If an instrument is away from zero volts, NanoApp brings it to zero first.

### Data folder {#data-folder}

The **Data folder**{.ui} section is where NanoApp keeps everything you make.

It shows the path. NanoApp keeps your users, projects and runs in it. By default it is a folder in your user
area; the page shows where.

Inside it the layout is `<data folder>/<user>/<project>/<run folder>/`, and each run folder has an `exports` folder for the
files you export.

- **Show folder**{.ui} opens it in the file manager.
- **Change…**{.ui} opens a window to choose another folder, **Choose the data folder**{.ui}. NanoApp needs to be allowed to write there.
- **Use default**{.ui} goes back to the usual folder. It is off while you already use it.

A new folder starts with its own users and projects. NanoApp does not copy or move what is in the old one, which stays where it was;
choose it again to see it. If you change the folder while a project is open, the bench closes first, and NanoApp brings the outputs to
zero.

If the folder cannot be used, a warning on the start screen says so and offers **Settings**{.ui}; you cannot make users or projects
until you choose a folder you can write to. See [When something goes wrong](problems.md#bench-problems).

### Plugins {#plugins-section}

**Plugins**{.ui} lists the plugins NanoApp knows, where each comes from and whether it is ready, and adds, updates, hides and
removes them. It has a page of its own: [Plugins in Settings](plugins.md).

## Doctor {#doctor}

**Doctor**{.ui} says what the computer lacks for NanoApp and its plugins, one line for each check, and what to do. It runs the
checks each time you open it, and again when you press **Check again**{.ui}. The first line says the version and the system,
for example **NanoApp 0.7.0 · Windows**.

![The Doctor page](../assets/pictures/settings-doctor.png)

Each line has a mark, a word, and a sentence:

| Mark | Word | Meaning |
|---|---|---|
| ✓ | **Fine**{.ui} | Checked, and all is well. |
| ! | **Warning**{.ui} | It works, but look: for example a plugin that does not say it was made for this system. |
| ✗ | **Problem**{.ui} | Something is missing and a plugin or the app will not work without it. |
| ? | **Look yourself**{.ui} | NanoApp cannot check it. The line says what to look at, and has **Open the page**{.ui} when there is a page to read. |

The word is always written, so the marks do not depend on colour. The lines check:

- **uv**: that it is installed, and its version. NanoApp needs it to build the plugins' environments. If it is missing the line has
  **How to install it**{.ui}.
- The **Data folder**, **Settings folder** and **Log folder**: that NanoApp can write in them.
- Each plugin: whether its environment is ready, and whether it says it was made for this system.
- What a plugin says it needs on the computer (a VISA driver, a vendor's software): a line for you to check by hand, with its
  page.
- **Git**, when a plugin comes from Git, and whether GitHub can be reached. These matter for plugins from Git and for the update
  check, and only for those.

**Copy the report**{.ui} puts all of it on the clipboard as plain text, to paste into a message to whoever helps you. The report
holds the NanoApp version, the system, each plugin with where it comes from and its state, and every check with its details,
including folder paths. It holds nothing from your data: no user, project, run or value. The page says **The report is copied.**

The page also has **Icons**{.ui}, with **Make the icons**{.ui}: it makes the Start-menu entry, the desktop icon or the applications
menu entry that starts NanoApp (see [The icons](install.md#icons)). A copy you unpacked from a zip makes no icons, and the page
says so.

## Updates {#updates}

**Updates**{.ui} shows the version you have, **NanoApp 0.7.0** for example, and one switch, **Look for a new version once a day**{.ui}.
On by default. When on, NanoApp asks GitHub once a day and says nothing when it cannot answer; it never installs anything without
your click. Under it a line says what is known: **Looking for a new version…**{.ui}, **NanoApp is up to date.**{.ui},
**Not looking for a new version.**{.ui}, or **NanoApp 0.8.0 is out. You have 0.7.0.**

When a newer one is out, the page offers what suits how you installed NanoApp:

- **Update to 0.8.0**: NanoApp closes, installs it and starts again. Off while a run is going or entries wait in the queue.
- **Open the release page**{.ui}: for a zip, which you replace with the new one.
- A command to copy, **Update NanoApp with this command:**{.ui}, for winget, Homebrew and the AUR.

See [Install and update](install.md#updating). **Help**{.ui} (the **?** button in the side bar) shows the version too.

## Languages {#languages}

NanoApp speaks English and Italian, and this guide too. **Language**{.ui} in [Settings](#settings) is a drop-down list of every
language the app has, each written in its own name. Choose one and the whole window changes at once. The choice is kept for the
user who made it, so each user can have a language of their own.

The side bar has a switch **Language**{.ui} too, at the bottom. It holds two languages: **EN**{.ui} and the last other language you
chose. Before you have chosen one it holds **IT**{.ui}, or, if there is no Italian, the first other language the app has. Press one to
change language. If the app has only English, the switch holds only **EN**{.ui}.

Choosing a language in Settings, or with the finder (<kbd>Ctrl K</kbd>, then **Language: Italiano**, for example), puts it on the
switch. With three or more languages the switch still shows two; pick the others in Settings.

When you press **Open guide**{.ui} in **Help**{.ui}, the guide opens in the language of the app. If the guide has no page in that
language, it opens in English.
