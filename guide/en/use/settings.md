# Settings and languages

## Settings {#settings}

Press **Settings**{.ui} in the side bar, or press <kbd>Ctrl ,</kbd>. A sheet opens over the window. A choice applies at once; there
is nothing to save. Press **Close**{.ui} (or <kbd>Esc</kbd>) when you are done. Pressing <kbd>F1</kbd> on this sheet opens the
guide at this page.

![The Settings sheet](../assets/pictures/settings.png)

| Setting | What it does |
|---|---|
| **Language**{.ui} | The language of the app. See [Languages](#languages). |
| **Appearance**{.ui} | **System**{.ui} follows your computer; **Light**{.ui} and **Dark**{.ui} stay as chosen. Kept for each user. |
| **Font**{.ui} | **Inter**{.ui} is the typeface that ships with NanoApp and looks the same on every computer. **System**{.ui} uses your computer's. |
| **Simulated instruments**{.ui} | **On**{.ui} lets you add the simulated source meter, for training and for trying an experiment before touching a sample. Everything made with it is tagged **Simulated**{.ui}. **Off**{.ui} hides it. |
| **After each run also write**{.ui} | Two switches, **CSV**{.ui} and **PNG**{.ui}, both on for a new user. When on, NanoApp writes that file by itself each time a run ends, into the run's `exports` folder. Kept for each user. |
| **Queue**{.ui} | **Tell me when the queue holds or ends**{.ui}, on at first. It sends a notification when the queue waits or ends (see [When you are away from the window](run.md#queue-tells)). Off, the window title and the taskbar still change. |
| **Data folder**{.ui} | Where NanoApp keeps everything you make. See [The data folder](#data-folder). |

The sun and moon switch at the bottom of the side bar is a shortcut for **Light**{.ui} and **Dark**{.ui}. The finder (<kbd>Ctrl K</kbd>) also
has commands for all three appearances.

**Simulated instruments** belongs to the computer, not to one user or one project. Changing it reopens the bench of an open project.
If an instrument is away from zero volts, NanoApp brings it to zero first.

### The data folder {#data-folder}

**Data folder**{.ui} shows the path. NanoApp keeps your users, projects and runs in it. By default it is a folder in your user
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
