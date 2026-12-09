# Your runs

Every run you make is kept as a folder in its project. The **Runs**{.ui} section (press <kbd>3</kbd>) lists them, newest first.

![The list of runs](../assets/pictures/runs.png)

The list has one row for each run, with these columns: **When**{.ui}, **Experiment**{.ui}, **Name**{.ui}, **Sample**{.ui},
**Parameters**{.ui}, **Points**{.ui}, **Time**{.ui} and **Ending**{.ui}. The ending is **Done**{.ui}, **Stopped**{.ui},
**Failed**{.ui} or **Interrupted**{.ui} (the program was closed while the run went). Some rows carry a tag after the ending:
**NOT safe**{.ui} (an output may have stayed live), **Simulated**{.ui} (made on simulated instruments) and **No limits**{.ui}
(made while a role worked without safety limits). Under the title, a line counts the runs and says when the last one was made.

## Open a run {#open}

Move to a row with <kbd>↑</kbd> <kbd>↓</kbd> and press <kbd>↵</kbd>, or double-click it, or select it and press **Open**{.ui}.

The page of a finished run shows what you asked and what you got:

- **Parameters**{.ui}, marked **as they ran**{.ui}: the values of the form, with their units.
- **Details**{.ui}: the name, the sample and the notes, and the folder the run is **Saved as**{.ui}.
  You can still edit the notes; they are saved when you leave the field, and the card says **Saved**{.ui}.
- **Instruments**{.ui}: which instrument and channel played each role, with the limits that held.
- The plot, with the result line, and the **Log**{.ui} of the run.
  The plot is the one the run drew: several curves with a legend, a family, a map, and a tab for each plot, as on the
  [run's page](run.md#plot). If a channel was kept on at the end, the result line says so.

Press **All runs**{.ui} (or <kbd>Esc</kbd>) to go back to the list. A run that ended **NOT safe** has a banner at the top.

A run that is still measuring can be opened, but not changed: **Edit details…**{.ui}, **Move to project…**{.ui} and
**Move to the trash**{.ui} are greyed.

## Reuse the values {#reuse}

To make a new run like an old one, open the old run (or select it) and press **Use these values**{.ui}. NanoApp opens the
experiment of that run with the same parameter values and the same sample in the form. Change what you need and press
**Start**{.ui} there.

For a run from another project (see [search](#search)), the button works only if the open project has that experiment. If it
does not, the button is off and the run says **Not in this project**{.ui}.

## Export {#export}

Open the run and press **Export…**{.ui} (<kbd>Ctrl E</kbd>). Choose one of:

- **Export as CSV**{.ui}: a text file, `points.csv`, with a header of column names and units, then a row for each point. Excel and
  other programs read it, with the symbols µ and Ω right.
- **Export as Feather**{.ui}: `points.feather`, the same table in a binary format that Python and other tools read fast.
- **Export as PNG**{.ui}: one image of each plot, at 300 dots per inch, named after its axes, for example `vg-ids.png`.
  A map is exported too, with its colour bar; several curves have a legend.

The files go into the folder `exports` inside the run's folder. A message says **Exported:** and the name, with a **Show**{.ui}
button that opens the folder. NanoApp never overwrites a file: a second export makes `points (2).csv`.

On disk the layout is `<data folder>/<user>/<project>/<run folder>/exports/`. The data folder is shown in **Settings**{.ui},
in the **Data folder**{.ui} section (see [The data folder](settings.md#data-folder)).

You can also export from the list without opening the run: right-click it and choose the format. NanoApp opens the run, writes the
file and closes it again.

For a new user **After each run also write**{.ui} in [Settings](settings.md#settings) starts with **CSV**{.ui} and **PNG**{.ui}
on, so every run already has `points.csv` and its plot as PNG in `exports` before you export anything. Exporting the
same format again makes `points (2).csv`. Turn the switches off there if you want files only when you ask.

The list itself can be exported: **Export the list**{.ui} offers **Export as CSV**{.ui} and **Export as Feather**{.ui}. It writes
`runs.csv` or `runs.feather` in the project's folder, with a row for each run now listed, so a filter makes it shorter. With **All projects**{.ui} chosen, the file is still written in the folder of the project you have open, and holds every run listed.

## Edit details and move {#details}

**Edit details…**{.ui} (<kbd>F2</kbd>) opens a sheet with **Name**{.ui}, **Sample**{.ui} and **Notes**{.ui}. Name and sample are one
line of at most 80 characters. Press **Save**{.ui}, or press <kbd>Ctrl ↵</kbd> in the notes. <kbd>Esc</kbd> cancels. A new name
renames the run's folder, because the folder name carries it. The status line says **Details saved**.

**Move to project…**{.ui} moves the run to another project of the same user. The sheet lists the projects; pick one, or choose
**New project…**{.ui} and type a name. You can move several runs at once. Then the status line says "Moved 2 runs to Hall bars",
with **Show**{.ui} to go there. NanoApp refuses if the run is already in that project or if the project does not offer the run's
experiment.

Both are in the run's menu: right-click a row, press the three dots, or press the menu key.

## Search across projects {#search}

**Filter runs**{.ui} (press <kbd>F3</kbd>) keeps the rows that match what you type. Each word you type must be the start of a word in
the run's name, sample, experiment, notes, date and time, project, or parameters (their names, values and units). So `S12`, `chip 4`,
`vds 0.1` and `2026-05-21` all find runs. **Clear the filter**{.ui} shows everything again. If nothing matches, the list says
**No run matches**{.ui}.

Beside the filter are two buttons, **This project**{.ui} and **All projects**{.ui}. Press <kbd>A</kbd> to switch between them (when no text field has
the focus). With **All projects**{.ui} the list gets a **Project**{.ui} column and holds the runs of every project of the user,
and the filter searches them all. Open a run from another project and its page says which project it is in.

<kbd>Ctrl F</kbd> opens a finder that lists users, projects, runs and commands as you type. Choose a run and it opens in
**All projects**{.ui}.

## The trash {#trash}

Select the run and press <kbd>Del</kbd>, or choose **Move to the trash**{.ui} in its menu. NanoApp asks first: **Move S12 to the
trash?** The run's folder goes to the system trash, nothing is deleted outright. If your computer has no trash, NanoApp refuses
and removes nothing.

![The menu of a run](../assets/pictures/runs-menu.png)

To trash several runs at once, select them: <kbd>Ctrl</kbd>-click adds or removes one, <kbd>Shift</kbd>-click or
<kbd>Shift ↑</kbd> <kbd>↓</kbd> extends from where you were, <kbd>Ctrl A</kbd> selects all. A line says how many are selected.
Only **Move to project…**{.ui} and **Move to the trash**{.ui} act on several; the other entries are greyed with
**Choose one run**{.ui}.

NanoApp has no button to restore a run or to empty the trash. To bring a run back, take its folder out of the trash with your file
manager. You cannot trash a run that is still measuring.
