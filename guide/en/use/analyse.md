# Comparing and analysing runs

!!! abstract "At a glance"
    **Analyse** applies an analysis to runs you already have; the result is a new run, linked to its inputs.
    **Compare** overlays their plots. Both start on the **Runs**{.ui} screen, and neither takes a run that is still measuring.

## What an analysis is {#what}

An analysis is whatever a plugin offers to compute from finished runs: a fit, a figure of merit, a table of one number per run.
NanoApp lists only the analyses that fit the runs selected, you choose one, fill in its form, and the result is kept as a
new run, linked back to the runs it read.

```mermaid
flowchart LR
  R["Selected runs"]:::made --> A["Analysis"]:::plugin --> N["New run"]:::made
  N -. "Input runs" .-> R
  classDef plugin fill:#8b3fd926,stroke:#8b3fd9
  classDef made fill:#2563eb,stroke:#2563eb,color:#ffffff,font-weight:600
```

The first-party plugin `fet-analyses` offers four for field-effect transistors: **Threshold voltage**, **Transconductance and
mobility**, **Output resistance** and **Gate leakage**. They are examples: any plugin can add its own (see
[Writing an analysis](../write/analysis.md)), and a transfer curve suggests three of these. A p-type device is mirrored, and
mobility needs the channel length, the width and the oxide capacitance.

## Choose an analysis {#analyse}

Select one or more runs, or open one, and press <kbd>Shift A</kbd>; or choose **Analyse…**{.ui} in the run's menu or on the
open run. (<kbd>A</kbd> alone switches **This project**{.ui} and **All projects**{.ui}.) A run that is still measuring is
refused (see [An analysis or a comparison is refused](problems.md#analysis-problems)).

A list opens with **Search the analyses**{.ui} ready:

- It holds the analyses that fit: those whose columns exist, with the right unit, in every selected run, and that take this many
  runs. NanoApp decides from the plugins' declarations, without starting anything.
- **Suggested**{.ui} comes first: what the experiment that made the run recommends. The others follow under their plugin's
  name; a plugin with many folds the rest under `Show 3 more`.
- A muted line counts those that need columns the runs lack. Click it to see them dimmed, each with its reason:
  `needs a column in V for “vg”`, `does not fit these runs`.
- Type to filter. <kbd>↑</kbd> <kbd>↓</kbd> move, <kbd>Page ↑</kbd> <kbd>Page ↓</kbd> move six, <kbd>↵</kbd> (or a click) chooses,
  <kbd>Esc</kbd> closes.

### The form {#form}

The form is an experiment's: settings with units and limits, then **Start**{.ui}. Two parts are specific:

- **Columns**{.ui}: one list for each column the analysis reads. NanoApp preselects by name (`vg` finds `vg`, `VG` or `v_g`),
  then the column chosen last time for this analysis, then the first with the right unit. A list reading **choose a column**
  or **not a column of these runs** needs another pick; an optional column may stay empty.
- Sample fields, such as channel length and width. They start from what was typed last for that sample and are saved on
  **Start**{.ui}, so each is typed once. With several samples there is a card `Sample S12` for each, and the analysis runs once
  per set of runs whose sample fields agree, all rows going into one result. A set with too few or too many runs for the
  analysis does not start, and the message names the sample.

**Start**{.ui} stays off until every needed column and field has a value. While it works the form stays open with
**Stop**{.ui}; at the end the result opens by itself. **Cancel**{.ui} closes the form.

### The result {#result}

The result is a new run in the project of the first run read, named after the analysis and the number of runs
(`Threshold voltage · 4 runs`), or by the run's name when it has one. It takes the sample the inputs share. In the
**Runs**{.ui} list it has its own icon and can be found by the analysis name.

Its page is any run's (see [Open a run](runs.md#open)): plots, table, **Log**{.ui}, details, export, rename, move. Instead of
**Instruments**{.ui} it has **Input runs**{.ui}, a link to each run read with the day it was made; one in the trash or missing is
muted, tagged **In the trash**{.ui} or **Not found**{.ui}. The runs it read show **Analyses of this run**{.ui}: the newest five
as links, then `and 3 more`.

If the analysis fails or is stopped, the result is kept with that outcome (**Failed**{.ui} or **Stopped**{.ui}) and the log
says why, and the form quotes the plugin's own words apart.

## Compare runs {#compare}

Select two or more runs and press <kbd>C</kbd>, or **Compare**{.ui} beside **Analyse…**{.ui} (it reads
**Choose two or more runs**{.ui} until then). NanoApp reads the runs and draws every plot they all declare on one figure: a card
per plot, a colour per run.

- Only plots with the same columns on both axes are shared. A plot with several curves, or a map, is left out and a line says
  so; with nothing in common the page reads **These runs have no plot in common.**
- A plot that only some of the runs declare is left out too. One note under the cards names them all: "Not in every run, left out: V_g and i_ds; i_g." It appears when a run lacks a plot the others have, for example one made with an older version of the experiment.
- The legend names what makes the runs differ: the parameters with different values (`Vds = 5 V`), else the columns holding one
  value per run, else the run names.
- The runs of a [series](run.md#series-repeat) are drawn one curve per step, coloured by the value of the step.
- Each card has the plot's switches, as on a run's plot: **Logarithmic scale**{.ui} draws the absolute value, as a transfer curve is read. The plot's own options (a right axis, ranges, reference lines, style) are drawn too; each run keeps its own colour. **Last points**{.ui} is not offered here: runs differ in length, so a window of the last points means nothing across them.

**Export PNG**{.ui} writes one image per plot (`compare-<x>-<y>.png`) and **Export CSV**{.ui} writes `compare.csv`, a series per
run, both into the `exports` folder of the first run. **Show folder**{.ui} opens it; nothing is overwritten, as with
[a single run](runs.md#export). <kbd>Esc</kbd> or **All runs**{.ui} goes back to the list.

### Sweeps there and back {#directions}

A plot can ask to draw the two directions of a sweep apart: forward solid, backward dashed, each cycle in a shade of the
curve's colour. The transfer curve does, so a hysteresis shows at once. It is the same while the run goes, in a stored run,
in Compare and in a PNG.
