# Your runs

!!! abstract "At a glance"
    Every run is kept as a folder in its project; the **Runs**{.ui} section (<kbd>3</kbd>) lists them, newest first.
    Open one to read it, export it, reuse its parameters, analyse it or compare it with others. Nothing is deleted outright:
    the trash is the system's.

![The list of runs](../assets/pictures/runs.png)

One row per run, with the columns **When**{.ui}, **Experiment**{.ui}, **Name**{.ui}, **Sample**{.ui}, **Parameters**{.ui},
**Points**{.ui}, **Time**{.ui} and **Outcome**{.ui}. The outcome is **Done**{.ui}, **Stopped**{.ui}, **Failed**{.ui} or
**Interrupted**{.ui} (the program closed while the run went). A run that is still measuring has an empty **Outcome**{.ui}
column and a **Running**{.ui} tag. Other tags may follow: **NOT safe**{.ui} (an output may have stayed
live), **Simulated**{.ui} (simulated instruments), **No limits**{.ui} (a role worked without safety limits) or, for a run made by a
[series](run.md#series-repeat), its place in it ("Series, step 3 of 30, 80 K"). A line under
the title counts the runs and says when the last one was made.

The list also holds the results of [analyses](analyse.md), marked with an icon.

## Open a run {#open}

Select a row and press <kbd>↵</kbd>, double-click it, or press **Open**{.ui}. <kbd>Esc</kbd> or **All runs**{.ui} goes back.

The page shows what was asked and what came out:

- **Parameters**{.ui}, marked **as they ran**{.ui}: the parameters of the form with their values and units.
- **Details**{.ui}: name, sample, notes, and the folder the run is **Saved as**{.ui}. The notes stay editable and are saved
  when the field loses focus (**Saved**{.ui}). Notes that cannot be written, for example on a full disk, stay with their run:
  the field shows them again, and NanoApp asks before it closes without them.
- **Instruments**{.ui}: which instrument and channel played each role, with the limits that held.
- The plot with its result line, and the **Log**{.ui}. The plot is the one the run drew (curves with a legend, a family, a map,
  a tab per plot; see [the run's page](run.md#plot)). The result line gives the number of points, the time and whether the
  outputs ended safe. The plot has the switches of a live run: **Logarithmic scale**{.ui}, and, on a plot that declares them,
  **Last points**{.ui} with its number and **Fit to data**{.ui} ([Read the plot](run.md#plot)). They change only what you see.

A run that ended **NOT safe**{.ui} also has a banner naming the channels that may still be live. A run that is still measuring
can be opened, but **Analyse…**{.ui}, **Compare**{.ui}, **Edit details…**{.ui}, **Move to project…**{.ui} and
**Move to the trash**{.ui} are off, and exporting is refused until it ends. Notes typed here meanwhile are saved at once; those of a run that another NanoApp is measuring are kept, and saved once it has ended, unless somebody changed its notes there: NanoApp then says so, and replaces them only when you leave the box again.

A run written by an older development version of NanoApp, or one whose record is damaged, is not in the list, though the project's
number of runs counts it. A run whose data file is missing is listed but does not open; see
[A run that cannot be read](problems.md#saving).

### Analyses and their inputs {#analysis-rows}

An analysis result is a run like the others, with two changes. Its page has **Input runs**{.ui} instead of **Instruments**{.ui}:
a link to each run it read. A run that has been read by analyses shows **Analyses of this run**{.ui}: the newest five, then
`and 3 more`. A link to a run in the trash or missing is muted, with **In the trash**{.ui} or **Not found**{.ui}.

## Reuse the parameters {#reuse}

**Use these parameters**{.ui}, on an open run or a selected row, switches to **Experiments**{.ui} and opens the run's
experiment with its parameters and the same sample. A value is taken only where the experiment still has a parameter or
channel setting of that name, type and unit; otherwise the field shows its default, so a number is never read in
another unit. File parameters are not restored (the form keeps its own file), and neither are the name and the notes.
For each role whose channel the instruments still has, the channel is restored with its settings and its At end choice;
a channel the instruments no longer has is dropped, and the form says so until another is chosen. Change what is needed
and press **Start**{.ui} there. While a run goes in the form, the form cannot be changed and the button is refused.

A run from another project (see [search](#search)) can be reused only if the open project has the experiment; otherwise the
button is off and the run says **Not in this project**{.ui}.

## Analyse and compare {#analyse-compare}

Both start from the Runs screen. Select one or more runs (or open one) and press <kbd>Shift A</kbd>, or choose
**Analyse…**{.ui} in the run's menu or on the open run. Select two or more and press <kbd>C</kbd> or **Compare**{.ui}. With
fewer than two runs the **Compare**{.ui} button is grey, <kbd>C</kbd> does nothing, and the **Compare**{.ui} entry of the run's
menu says **Choose two or more runs**{.ui}. Neither takes a run that is still measuring. What they do is in
[Comparing and analysing runs](analyse.md).

## Export {#export}

Open the run, press **Export…**{.ui} (<kbd>Ctrl E</kbd>) and choose:

- **Export as CSV**{.ui}: `points.csv`, a header of column names and units, then one row per point. µ and Ω survive in Excel.
- **Export as Feather**{.ui}: `points.feather`, the same table in a binary format that Python reads fast.
- **Export as PNG**{.ui}: one image per plot at 300 dpi, named after its axes (`vg-ids.png`). A map keeps its colour bar,
  several curves their legend.

The files go into `exports` inside the run's folder, which is made when the first file is written. The message
**Exported:** names the file (the `exports` folder when several PNGs were written) and **Show**{.ui} opens the run's folder. An existing file is never overwritten: a second export makes `points (2).csv`. To export without opening the run,
right-click its row and choose the format.

??? note "Details: what a run's folder holds"
    `run.json` (the record), `points.jsonl`, `log.jsonl`, `inputs/` (a copy of each file parameter) and `exports/`. The
    folder sits at `<data folder>/<user>/<project>/<run folder>/`; the data folder is set in
    [Settings](settings.md#data-folder). **After each run also write**{.ui} in [Settings](settings.md#settings) starts with
    **CSV**{.ui} and **PNG**{.ui} on, so `exports` already holds both before anything is exported by hand. With both switched off, a run has no `exports` folder
    until the first export.

**Export the list**{.ui} offers **Export as CSV**{.ui} and **Export as Feather**{.ui}: `runs.csv` or `runs.feather` in the
open project's folder, one row per run currently listed, so a filter shortens it. With **All projects**{.ui} the file still
goes to the open project and holds every run listed. The message **Exported:** appears as for a run, without **Show**{.ui}.

## Edit details and move {#details}

**Edit details…**{.ui} (<kbd>F2</kbd>) opens **Name**{.ui} and **Sample**{.ui} (one line each, at most 80 characters) and
**Notes**{.ui}. Press **Save**{.ui}, <kbd>↵</kbd> in the name or the sample, or <kbd>Ctrl ↵</kbd> in the notes; <kbd>Esc</kbd>
cancels. A notice says **Details saved**{.ui}; if nothing changed, nothing is written. Only a new name renames the run's
folder: a new sample or new notes leave it as it is.

**Move to project…**{.ui} moves one or several runs to another project of the same user: pick a project (the one the runs are in
is not offered) or choose **New project…**{.ui}. A notice ("Moved 2 runs to Hall bars") stays for ten seconds, and **Show**{.ui}
in it opens the **Runs**{.ui} of that project. When runs from several projects are selected (**All projects**{.ui}), the whole
move is refused if one of them is already in the target project. A run can go to a project that does not offer its experiment;
it just cannot be reused there.

Both are in the run's menu: right-click a row, press the three dots, or press the menu key (<kbd>Shift F10</kbd>).

## Find runs {#search}

**Filter runs**{.ui} (<kbd>F3</kbd>) keeps the rows that match. Each word typed must begin a word in the name, sample,
experiment, notes, date and time, project, or parameters (names, values, units): `S12`, `chip 4`, `vds 0.1` and `2026-05-21`
all work. **Clear the filter**{.ui} restores the list; with no match it says **No run matches**{.ui}.

**This project**{.ui} and **All projects**{.ui} switch the scope (<kbd>A</kbd>, when no text field has focus). With
**All projects**{.ui} the list gains a **Project**{.ui} column and the filter searches every project of the user.

<kbd>Ctrl F</kbd> opens the finder for users, projects, runs and commands. It lists at most five runs, the best match first and then the newest, matched on name, experiment, sample,
project and date (not on notes or parameters, which only the filter reads). A run chosen there opens in **All projects**{.ui}.

## The trash {#trash}

Select the run and press <kbd>Del</kbd>, or choose **Move to the trash**{.ui} in its menu. After a confirmation
(**Move S12 to the trash?**, with the run's name, or its experiment when it has no name; for several runs, how many), the run's
folder goes to the system trash, a notice says so, and an open run is closed. Without a trash, NanoApp refuses and says that
this computer has no trash. With several runs it stops at the first one that fails, and those already moved stay in the trash.
A run that is still measuring cannot be trashed.

![The menu of a run](../assets/pictures/runs-menu.png)

To select several: <kbd>Ctrl</kbd>-click adds or removes one, <kbd>Shift</kbd>-click or <kbd>Shift ↑</kbd> <kbd>↓</kbd> extends,
<kbd>Ctrl A</kbd> takes all. A line counts them. **Analyse…**{.ui}, **Compare**{.ui}, **Move to project…**{.ui} and **Move to the trash**{.ui} act on
several; the other entries read **Choose one run**{.ui}.

There is no restore button and no way to empty the trash from NanoApp: to bring a run back, take its folder out of the
system trash with the file manager.
