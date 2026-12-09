# Your runs

!!! abstract "At a glance"
    Every run is kept as a folder in its project; the **Runs**{.ui} section (<kbd>3</kbd>) lists them, newest first.
    Open one to read it, export it, reuse its values, analyse it or compare it with others. Nothing is deleted outright:
    the trash is the system's.

![The list of runs](../assets/pictures/runs.png)

One row per run, with the columns **When**{.ui}, **Experiment**{.ui}, **Name**{.ui}, **Sample**{.ui}, **Parameters**{.ui},
**Points**{.ui}, **Time**{.ui} and **Ending**{.ui}. The ending is **Done**{.ui}, **Stopped**{.ui}, **Failed**{.ui} or
**Interrupted**{.ui} (the program closed while the run went). A tag may follow: **NOT safe**{.ui} (an output may have stayed
live), **Simulated**{.ui} (simulated instruments) or **No limits**{.ui} (a role worked without safety limits). A line under
the title counts the runs and says when the last one was made.

The list also holds the results of [analyses](analyse.md), marked with an icon.

## Open a run {#open}

Select a row and press <kbd>↵</kbd>, double-click it, or press **Open**{.ui}. <kbd>Esc</kbd> or **All runs**{.ui} goes back.

The page shows what was asked and what came out:

- **Parameters**{.ui}, marked **as they ran**{.ui}: the form's values, with units.
- **Details**{.ui}: name, sample, notes, and the folder the run is **Saved as**{.ui}. The notes stay editable and are saved
  when the field loses focus (**Saved**{.ui}).
- **Instruments**{.ui}: which instrument and channel played each role, with the limits that held.
- The plot with its result line, and the **Log**{.ui}. The plot is the one the run drew (curves with a legend, a family, a map,
  a tab per plot; see [the run's page](run.md#plot)). A channel left on at the end is named in the result line.

A run that ended **NOT safe** carries a banner. A run still measuring can be opened but not changed: **Edit details…**{.ui},
**Move to project…**{.ui} and **Move to the trash**{.ui} are off.

A run written by an older development version of NanoApp, or one whose record is damaged, does not open; see
[Saving, exporting and moving runs](problems.md#saving).

### Analyses and their inputs {#analysis-rows}

An analysis result is a run like the others, with two changes. Its page has **Input runs**{.ui} instead of **Instruments**{.ui}:
a link to each run it read. A run that has been read by analyses shows **Analyses of this run**{.ui}: the newest five, then
`and 3 more`. A link to a run in the trash or missing is muted, with **In the trash**{.ui} or **Not found**{.ui}.

## Reuse the values {#reuse}

**Use these parameters**{.ui}, on an open run or a selected row, opens the run's experiment with its parameter values and sample
in the form. It also restores the channel each role used, with that channel's settings and ending, where the bench still
has them. Change what is needed and press **Start**{.ui} there.

A run from another project (see [search](#search)) can be reused only if the open project has the experiment; otherwise the
button is off and the run says **Not in this project**{.ui}.

## Analyse and compare {#analyse-compare}

Both start from the Runs screen. Select one or more runs (or open one) and press <kbd>Shift A</kbd>, or choose
**Analyse…**{.ui} in the run's menu or on the open run. Select two or more and press <kbd>C</kbd> or **Compare**{.ui}; with
fewer the button reads **Choose two or more runs**{.ui}. Neither takes a run that is still measuring. What they do is in
[Comparing and analysing runs](analyse.md).

## Export {#export}

Open the run, press **Export…**{.ui} (<kbd>Ctrl E</kbd>) and choose:

- **Export as CSV**{.ui}: `points.csv`, a header of column names and units, then one row per point. µ and Ω survive in Excel.
- **Export as Feather**{.ui}: `points.feather`, the same table in a binary format that Python reads fast.
- **Export as PNG**{.ui}: one image per plot at 300 dpi, named after its axes (`vg-ids.png`). A map keeps its colour bar,
  several curves their legend.

The files go into `exports` inside the run's folder; the message **Exported:** names the file and **Show**{.ui} opens
the folder. An existing file is never overwritten: a second export makes `points (2).csv`. To export without opening the run,
right-click its row and choose the format.

??? note "Details: what a run's folder holds"
    `run.json` (the record), `points.jsonl`, `log.jsonl`, `inputs/` (a copy of each file parameter) and `exports/`. The
    folder sits at `<data folder>/<user>/<project>/<run folder>/`; the data folder is set in
    [Settings](settings.md#data-folder). **After each run also write**{.ui} in [Settings](settings.md#settings) starts with
    **CSV**{.ui} and **PNG**{.ui} on, so `exports` already holds both before anything is exported by hand.

**Export the list**{.ui} offers **Export as CSV**{.ui} and **Export as Feather**{.ui}: `runs.csv` or `runs.feather` in the
open project's folder, one row per run currently listed, so a filter shortens it. With **All projects**{.ui} the file still
goes to the open project and holds every run listed.

## Edit details and move {#details}

**Edit details…**{.ui} (<kbd>F2</kbd>) opens **Name**{.ui}, **Sample**{.ui} (one line, at most 80 characters) and
**Notes**{.ui}. Press **Save**{.ui}, or <kbd>Ctrl ↵</kbd> in the notes; <kbd>Esc</kbd> cancels. A new name renames the run's
folder.

**Move to project…**{.ui} moves one or several runs to another project of the same user: pick a project or choose
**New project…**{.ui}. The status line reports it ("Moved 2 runs to Hall bars") with **Show**{.ui}. It is refused if the run is
already there or the project does not offer the run's experiment.

Both are in the run's menu: right-click a row, press the three dots, or press the menu key (<kbd>Shift F10</kbd>).

## Find runs {#search}

**Filter runs**{.ui} (<kbd>F3</kbd>) keeps the rows that match. Each word typed must begin a word in the name, sample,
experiment, notes, date and time, project, or parameters (names, values, units): `S12`, `chip 4`, `vds 0.1` and `2026-05-21`
all work. **Clear the filter**{.ui} restores the list; with no match it says **No run matches**{.ui}.

**This project**{.ui} and **All projects**{.ui} switch the scope (<kbd>A</kbd>, when no text field has focus). With
**All projects**{.ui} the list gains a **Project**{.ui} column and the filter searches every project of the user.

<kbd>Ctrl F</kbd> opens the finder for users, projects, runs and commands. It lists the five newest runs that match, and a
run chosen there opens in **All projects**{.ui}.

## The trash {#trash}

Select the run and press <kbd>Del</kbd>, or choose **Move to the trash**{.ui} in its menu. After a confirmation
(**Move S12 to the trash?**), the run's folder goes to the system trash. Without a trash, NanoApp refuses and removes nothing.
A run that is still measuring cannot be trashed.

![The menu of a run](../assets/pictures/runs-menu.png)

To select several: <kbd>Ctrl</kbd>-click adds or removes one, <kbd>Shift</kbd>-click or <kbd>Shift ↑</kbd> <kbd>↓</kbd> extends,
<kbd>Ctrl A</kbd> takes all. A line counts them. Only **Move to project…**{.ui} and **Move to the trash**{.ui} act on several;
the other entries read **Choose one run**{.ui}.

There is no restore button and no way to empty the trash from NanoApp: to bring a run back, take its folder out of the
system trash with the file manager.
