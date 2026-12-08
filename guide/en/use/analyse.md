# Comparing and analysing runs

Two things you can do with runs you already have. **Compare** draws their plots on top of each other.
**Analyse** runs an analysis on them: a fit, a number for each run. The result is a new run, kept like any other.

## Compare {#compare}

On the **Runs**{.ui} screen select two or more runs (see [Trash](runs.md#trash) for how to select several) and press
<kbd>C</kbd>, or the **Compare**{.ui} button beside **Analyse…**{.ui}. NanoApp reads the runs and draws each plot they all
declare on one figure, one card per plot, one colour per run.

- Only plots with the same columns on both axes are shared. A plot of several curves or a map is left out, and a
  line says so. If no plot is shared the page says **These runs have no plot in common.**
- A run still measuring cannot be compared. Wait for it to end.
- The legend names what makes the runs differ: the parameters whose values are not the same in every run (`Vds = 5 V`), else
  the columns that hold one value in each run, else the names of the runs.
- Each card has **Linear**{.ui} and **Log**{.ui} for the y axis. A log axis draws the absolute value, as a transfer curve is read.

**Export PNG**{.ui} writes one image for each plot, named `compare-<x>-<y>.png`, and **Export CSV**{.ui} writes
`compare.csv`, with a series for each run. They go into the `exports` folder of the first run, and the message says
where. **Show folder**{.ui} opens it. NanoApp never overwrites a file, as with
[a single run](runs.md#export). Press <kbd>Esc</kbd> or **All runs**{.ui} to go back to the list.

### Sweeps there and back {#directions}

A plot can ask to draw the two directions of a sweep apart: the forward sweep solid, the backward one dashed, and each
cycle in a shade of the curve's colour. The transfer curve does it, so a hysteresis shows at once. It is the same
while the run goes, in a stored run, in Compare and in a PNG.

## Analyse {#analyse}

Select one or more runs, or open one, and press <kbd>Shift A</kbd>. You can also use **Analyse…**{.ui} in the run's menu and
the button of the same name on an open run. (<kbd>A</kbd> alone still switches **This project**{.ui} and **All projects**{.ui}.)

A list opens with the search field ready, **Search the analyses**{.ui}:

- It holds only the analyses that fit: those whose columns exist, with the right unit, in every selected run, and
  that take this many runs. NanoApp decides it from the plugins' declarations, without starting anything.
- **Suggested**{.ui} comes first: what the experiment that made the run recommends. Then the others, under the name of
  their plugin; a plugin with many analyses folds the rest under `and 3 more`.
- A muted line says how many more need columns these runs lack. Click it to see them, dimmed, each with the reason:
  `needs a column in V for “vg”`, `does not fit these runs`.
- Type to filter. <kbd>↑</kbd> <kbd>↓</kbd> move, <kbd>↵</kbd> (or a click) chooses, <kbd>Esc</kbd> closes.

### The form {#form}

The form is the one of an experiment: settings with their units and limits, and **Start**{.ui}. Two parts are
specific to analyses:

- **Columns**{.ui}: one list for each column the analysis reads. NanoApp picks one for you, by name (`vg` finds `vg`, `VG`
  or `v_g`), then the one you chose last time for this analysis, then the first column with the right unit. If a
  list says **choose a column** or **not a column of these runs**, pick another. A column marked optional may stay empty.
- Sample fields, such as the channel length and width. They are filled with what you typed last for that sample and saved
  when you press **Start**{.ui}, so you type each once. With runs of several samples there is one card
  `Sample S12` for each, and one value for each sample. The analysis then runs once for each set of runs whose
  sample fields hold the same values, and all its rows go into one result; with one sample, the usual case, it runs once.
  If one of those sets has too few or too many runs for the analysis, it does not start, and the message names the sample.

**Start**{.ui} stays off until every column and every field that is needed has a value. While the analysis works the form
stays open with **Stop**{.ui}; when it ends, the result opens by itself. **Cancel**{.ui} closes the form.

### The result {#result}

The result is a new run, in the project of the first run it read. Its name is the analysis and the number of runs,
`Threshold voltage · 4 runs`, or the run's name when there is one. When the runs share a sample, so does it. In
the **Runs**{.ui} list it has its own icon, and it can be searched by the name of the analysis.

Its page is that of any run (see [Open a run](runs.md#open)): plots, table, **Log**{.ui}, details, export, rename, move.
One card differs. Instead of **Instruments**{.ui} it has **Input runs**{.ui}, a link to each run it read, with the day
it was made. A run that was moved to the trash, or is not found, is shown muted with a tag **In the trash**{.ui} or
**Not found**{.ui}. The runs it read have a card **Analyses of this run**{.ui} with the newest five, each a link, then a line such as `and 3 more`.

If the analysis fails or you press **Stop**{.ui}, the result is kept with that ending, **Failed**{.ui} or **Stopped**{.ui}, and
the log says why.

To write an analysis of your own, see [Writing an analysis](../write/analysis.md).
