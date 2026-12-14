# A run

A run is one measurement: an experiment started once, with its parameters, data, plot and log, saved in a folder of its own. It is
made from an experiment's page; read [Experiments](experiments.md) first for the form.

!!! abstract "At a glance"
    **Start**{.ui} makes one run; **Pause**{.ui} and **Stop**{.ui} act at the next checkpoint. **Add to queue**{.ui} lines runs
    up, and **Add a series…**{.ui} adds one entry per value of a parameter. The queue goes on after each run that ends **Done**
    and waits at hold points, after a problem, and when what an entry would run has changed.

## Name the run {#details}

**Details (optional)**{.ui} has three fields, all optional and all searchable later: **Name**{.ui} (a short name, for example
`S12`), **Sample**{.ui} (`chip 4`) and **Notes**{.ui} (saved when the field is left).

**Saved as**{.ui} shows the name the run's folder will get: date and time, experiment, **Name**{.ui} and the parameters
the experiment puts in a name. Before the start the date and time are shown as `YYYY-MM-DD_hhmmss`, for example
`YYYY-MM-DD_hhmmss_transfer-curve_S12_vds=0.1V`, because the folder is named when **Start**{.ui} is pressed. From then on the
real name is shown, for example `2026-05-21_140213_transfer-curve_S12_vds=0.1V`, and it does not change. If the name is
taken, the folder gets ` (2)` after it.

## Start, pause and stop {#start-pause-stop}

1. Fill in the form. If the run cannot start, a red line under **Start**{.ui} says why and may offer **Go to the bench**{.ui},
   **All outputs to 0 V**{.ui}, **Go to the run**{.ui} or **Prepare**{.ui}. A channel [kept on](bench.md#kept) by an earlier
   run also refuses it, unless the experiment uses that channel: the run then takes it over and starts from the value it has.
2. Press **Start**{.ui} or <kbd>Ctrl ↵</kbd> (also in **Notes**{.ui}). An experiment with a summary opens
   **Before this run**{.ui} (see [Confirm before the run](experiments.md#before-run)) first. While the [queue](#queue) is on,
   **Start**{.ui} is hidden and <kbd>Ctrl ↵</kbd> is refused.

![A run going](../assets/pictures/run-running.png)

While it runs, its form is locked (**Locked while measuring**{.ui}; only the notes stay editable) and so is the bench
(**In a run**{.ui}); the status line shows the state and the time on every section ("Running 00:38").

However a run ends (the experiment reaches its end, **Stop**{.ui} or an error), NanoApp then brings every output to zero.
The one exception is a channel whose **At the end**{.ui} is **Keep on**{.ui}: it stays on, as it is, after **Done**{.ui}
and after **Stopped**{.ui}, and the result line names it ("gate kept on at 1.200 V"). **All outputs to 0 V**{.ui}
on the bench zeroes it afterwards. After **Failed**{.ui} there is no exception: NanoApp tries to bring every channel to
zero, kept ones included.

The form of any other experiment stays free, so the next measurement can be set up meanwhile. Its **Start**{.ui} waits
for the run to end; **Add to queue**{.ui} (or <kbd>Ctrl ↵</kbd>) lines it up to follow, with the parameters shown.

```mermaid
flowchart LR
  A["Starting"] --> B["Running"]
  B <--> C["Paused"]
  A & B & C -- Stop --> E["Stopping"]
  A & B & C -- "experiment ends" --> F["Bringing instruments safe"]
  E --> F
  F --> D["Done"]
  F --> G["Stopped"]
  F --> H["Failed"]
```

- **Pause**{.ui} (or <kbd>Space</kbd>, when the cursor is not in a text field such as **Notes**{.ui}) works only while the
  run is running. It stops the run at its next checkpoint, a point the experiment chose as safe to wait. Instruments stay where
  they are. **Resume**{.ui} goes on.
- **Stop**{.ui} (or <kbd>Ctrl .</kbd>) works while the run starts, runs or is paused. It ends the run at its next checkpoint
  and the outputs are brought to zero as described above. The run ends **Stopped**{.ui} with the points measured so far.
- **Done**{.ui}: the experiment reached its end. **Failed**{.ui}: see [A run that fails](#failed). Both, like **Stopped**{.ui},
  come after "Bringing instruments safe".

The run goes on when its page is left. On every other screen a bar at the top shows it ("Running S12 · Transfer curve", "47 of 81
points · 00:38"; while a queue runs, "Run 2 of 5 · Running S12 · Transfer curve"), with **Show**{.ui} to come back and
**Stop**{.ui}; <kbd>Ctrl .</kbd> stops from any section. The finder
(<kbd>Ctrl F</kbd>) also lists pause, stop, queue and export commands.

Leaving the project during a run asks **Stop and leave**{.ui} or **Stay**{.ui}; if the run would not end,
**Leave anyway**{.ui} closes the project and may leave the instruments as they are.

## Read the plot {#plot}

The plot draws the run point by point, with progress, time elapsed and roughly the time left. When the run ends, a line
says **Done**{.ui}, **Stopped**{.ui} or, for a run that failed, **Stopped by an error**{.ui}. It continues with the points, the
duration (for a run that finished only), the state of the outputs ("outputs at zero", "gate kept on at 1.200 V", **NOT safe**{.ui}
or "safety not recorded") and what was exported ("saved as CSV and PNG", "Exporting…"). For a failed run it gives the outputs
and "N points saved".

Point at the curve, or click the plot and use <kbd>←</kbd> <kbd>→</kbd>, to read a point.
**Logarithmic scale**{.ui} (<kbd>L</kbd>) puts the vertical axis in logarithms, for currents that span decades. The plot
has no zoom.

??? note "Details: plot keys"
    <kbd>Home</kbd> and <kbd>End</kbd> go to the first and last point; <kbd>Esc</kbd> ends a reading started with keys. A plot
    that also offers a horizontal log axis says **Logarithmic y axis**{.ui} and **Logarithmic x axis**{.ui}
    (<kbd>Shift L</kbd>).

### Several curves on one plot {#curves}

An experiment can draw more curves on the same axes, for example drain and gate current against gate voltage, each named in
the **legend** on the right.

![Two curves on a logarithmic axis, with the legend on the right](../assets/pictures/run-curves.png)

Click a name (or <kbd>↑</kbd> <kbd>↓</kbd> and <kbd>Space</kbd>) to hide its curve; again to show it. Every curve is
still measured and saved. <kbd>↑</kbd> <kbd>↓</kbd> on the plot move the reading from curve to curve.

### A family of curves {#families}

A family is one curve per value of another column: the output characteristic of a transistor is the drain current against the
drain voltage, one curve per gate voltage. NanoApp draws a curve for each value it meets and the legend names them
("Vg -10 V", "Vg -5 V", …).

![An output characteristic: one curve for each gate voltage, drawn as the run goes](../assets/pictures/run-family.png)

A family shows at most 24 curves; the rest are folded into one grey curve, **Others**. While the run goes, a family with more than 24 values shows only the latest 20 curves, so that the line
being measured stays in view; when the run ends the plot follows the rule above again, with every curve measured.

### A map {#maps}

An experiment that measures a value over a grid, such as a lock-in signal while gate and bias are swept, gets a **map**: one
cell per pair of values, coloured by the value (colour bar on the right), filling in the order of the measurement.

![A map filling in: the colour bar on the right, the colour scale above](../assets/pictures/run-map.png)

**Colour scale**: **Linear**{.ui} divides the range evenly; **Log**{.ui} suits values over decades (cells at zero or below
are grey and counted); **Symmetric**{.ui} puts zero mid-bar, for signed values such as X, Y or a phase. Point at a cell,
or click the map and use the arrow keys, to read it. A grid of more than 4 000 000 cells in all (2000 × 2000) is not drawn ("This grid has too many cells to draw"), but the data is saved.
A map goes into **Export as PNG**{.ui} like a line plot (see [Export](runs.md#export)).

### Several plots, as tabs {#tabs}

An experiment may draw several plots, for example X, Y, R and the phase as four maps, named by tabs above the plot;
<kbd>Alt 1</kbd> to <kbd>Alt 9</kbd> pick one.

## Read the log {#log}

The **Log**{.ui} card appears when the run starts and is saved with it, so [Runs](runs.md#open) shows the log of an old
run. Each line has the time, who spoke (`core` is NanoApp, `experiment` the measurement's own code) and the words: every
change of state, warnings and errors. **Only warnings and errors**{.ui} hides the other lines. <kbd>End</kbd> jumps to the
end, <kbd>Ctrl C</kbd> copies the selected lines.

??? note "Details: state lines in the log"
    NanoApp's state lines are in English: "State: starting", "State: running", "State: paused", "State: stopping", "State: making
    safe", then "State: done", "State: stopped" or "State: failed". A run that is stopped logs "State: stopped", as its tag
    says **Stopped**{.ui}.

## A run that fails {#failed}

A run fails when the experiment raises an error, its program stops, an instrument stops answering, or the data cannot be
saved. It also fails when an output cannot be brought to zero at the end: then even a run that was stopped or had finished is
**Failed**{.ui} and **NOT safe**{.ui}. NanoApp keeps every point measured and tries to bring every output to zero, a channel
set to **Keep on**{.ui} included. An instrument it cannot reach is reported **NOT safe**{.ui}. The tag says **Failed**{.ui}.

![A run that failed](../assets/pictures/run-failed.png)

**Details**{.ui} shows the error, the file and the line; **Copy details**{.ui} puts them on the clipboard for the
author of the experiment.

If an output could not be brought to zero, the tag says "Failed · NOT safe" and **NOT safe**{.ui} shows in red on the result
line, in a banner and on the bench. Look at the instrument first, then press **All outputs to 0 V**{.ui}; see [When something goes wrong](problems.md#run-problems).
After a failure or a stop, change the form and press **Start**{.ui} again.

## After a run {#after}

Data is saved as the run goes. Then:

- **Export as…**{.ui} (<kbd>Ctrl E</kbd>) writes **Export as CSV**{.ui}, **Export as Feather**{.ui} or **Export as PNG**{.ui}
  (the plot); see [Export](runs.md#export);
- **Show in the file manager**{.ui} opens the run's folder;
- **Open in Runs**{.ui} opens it in the [list of runs](runs.md).

??? note "Details: the run's folder and automatic exports"
    The folder holds `run.json` (the record), `points.jsonl`, `log.jsonl`, `inputs/` (a copy of each
    [file parameter](experiments.md#file)) and `exports/`.

    For a new user **After each run also write**{.ui} in [Settings](settings.md#settings) has **CSV**{.ui} and **PNG**{.ui}
    on: the result line says "saved as CSV and PNG" and `exports` already holds `points.csv` and the plot.
    **Export as…**{.ui} again writes `points (2).csv`, since NanoApp never overwrites a file. With the switches off,
    nothing is written there until an export.

## Line runs up in the queue {#queue}

The queue runs several runs one after another. Each entry is a copy of the form at the moment it was added; a hold point
is a line between two entries where the queue waits.

```mermaid
flowchart LR
  subgraph Q["Queue · 3 waiting"]
    A["Entry 1"] --> B["Entry 2"] --> H["Hold here"]:::queue --> C["Entry 3"]
  end
  Q --> R["Run"]
  classDef queue fill:#d9770626,stroke:#c27a0e
```

1. Fill in the form and press **Add to queue**{.ui} (<kbd>Ctrl Shift ↵</kbd>), under **More than one run?**{.ui}.
2. Change the form and add again. The card **Queue**{.ui} lists the entries in order with what differs from the one before
   ("vds = 0.2 V") and a count (**3 waiting**).
3. Press **Run the queue**{.ui}, shown when no run is going.

![A queue of runs](../assets/pictures/queue.png)

After each run that ends **Done**, the next entry starts ("Run 2 of 5"). Entries can still be added while the queue is on.
<kbd>Alt ↑</kbd> <kbd>Alt ↓</kbd> move an entry, <kbd>Del</kbd> removes it, <kbd>↵</kbd> (or **Edit**{.ui}) takes it back
into the form to change and add again. While a run goes the form is locked: the entry stays and the page says "Cannot edit while
a run goes: the form is locked". If the form refuses the entry, it cannot always be put back: "The entry could not be put back
into the queue and is lost" means it is gone and has to be added again from the form.

An experiment with a [summary](experiments.md#before-run) gets it made when the entry is added, so the queue does not stop to
ask; it shows under the entry and goes into the run's record. Before the entry starts, the queue asks the experiment
again: see [When the queue waits](#hold).

![A queue whose entries keep their summaries](../assets/pictures/queue-confirm.png)

### One entry for each value {#series}

**Add a series…**{.ui} measures the same thing at many values of one parameter. The button is off when the experiment has no numeric parameter.

```mermaid
flowchart LR
  S["Series: vds = 0.1, 0.2, 0.5"]:::queue --> A["Entry · vds = 0.1 V"]
  S --> B["Entry · vds = 0.2 V"]
  S --> C["Entry · vds = 0.5 V"]
  classDef queue fill:#d9770626,stroke:#c27a0e
```

1. Choose the **Parameter**{.ui}. The list holds the experiment's numeric parameters (number and whole number); fields of
   channel blocks, such as the **Start**{.ui} of a source, are not offered.
2. Type the **Values**{.ui}: a list, `0.1, 0.2, 0.5` (separated by `;` where the decimal comma is used), or a range
   `0.1:0.5:0.1` (from, to, step). The last value is included when the steps reach it exactly: `0.1:0.5:0.15` gives 0.1, 0.25
   and 0.4. The line under the field says how many runs that makes (at most 200), or what is wrong.
3. Press **Add**{.ui}, which is on only while that line shows no problem. The dialog closes. If the experiment or the bench
   still refuses a value, the page shows "Could not add the series: …" and nothing is added: a series goes in whole or not at all.

**Wait for me between runs**{.ui} (off at first) puts a hold point between each two runs: run, hold, run, hold, run.

![A series that waits for you](../assets/pictures/series-wait.png)

### Repeat queued runs as a series {#series-repeat}

**Add a series…**{.ui} repeats the form in front of you. To repeat what is already in the queue, even several experiments
at each value, make a series of the queued runs: they were filled in the usual way when they were added, so no second form
opens.

![A series in the queue, under its heading](../assets/pictures/queue-series.png)

1. Choose the runs. Click one, then <kbd>Shift</kbd> and click another to take all those between, or <kbd>Ctrl</kbd> and click
   to add or take out one. From the keyboard, <kbd>Shift ↑</kbd> <kbd>Shift ↓</kbd> extend the choice and <kbd>Ctrl A</kbd>
   takes every waiting run. A hold point is never chosen, and a plain click goes back to one run.
2. Press <kbd>S</kbd>, or choose **Repeat as a series…**{.ui} in the **⋯** menu of a chosen run. With no choice, it repeats
   the run you are on.
3. The dialog is the one of **Add a series…**{.ui}. The **Parameter**{.ui} list offers the values every chosen run has (for
   example `vds` for an output curve and a transfer curve), and **Temperature** when the bench has a temperature
   controller. **Values**{.ui} and **Add**{.ui} work as above.
4. The chosen runs are replaced by one block of them for each value, in their order: runs A and B over 0.1 and 0.2 become A at
   0.1, B at 0.1, A at 0.2, B at 0.2. The line under the field counts both ("That makes 4 runs in 2 steps: 0.1, 0.2"), and
   the series holds at most 200 runs in all.

**Wait for me between steps**{.ui} puts a hold point between the blocks (it reads **Wait for me between runs**{.ui} when each
block is one run).
When the bench has several temperature controllers, an amber line says that the series uses the first; it does not stop the
**Add**{.ui}.

In the queue the rows stay ordinary rows (move, edit, remove, hold points). Each series has a band beside its rows and a
heading above them, "Series 1 · step 3 of 30, 80 K". **Remove**{.ui} in the **⋯** menu of the heading removes the rows of
that series that are still waiting; a run that is going is not touched.

### A series over the temperature {#series-temperature}

With **Temperature** as the parameter, each step begins with a [Set temperature](experiments.md#set-temperature) run
that sets the controller to the step's value and waits until it has settled; then come the step's runs. The controller
stays on at that value through the step's runs, through a held or stopped queue and after the series, until another run sets
it or you zero it on the bench (see [A channel kept on](bench.md#kept)).

If the temperature does not settle in time, that **Set temperature** run fails ("79.2 K, not within 0.1 K of 80 K after 30
min") and the queue waits as for any failed run (see [When the queue waits](#hold)); the runs of the step stay behind it.
**Continue**{.ui} tries the temperature again; **Remove**{.ui} on that run skips it.

In [Runs](runs.md) each run of a series says its place in a tag, "Series, step 3 of 30, 80 K". Select them and
press <kbd>C</kbd> to [compare](analyse.md#compare) them: one curve per step, coloured by the value of the step.

### When the queue waits {#hold}

The queue goes on only after a run that ended **Done**. At each entry's turn it checks that the bench is ready, that the form is
still valid, and that the summary is the one kept when the entry was added.

```mermaid
flowchart LR
  T["Entry's turn"] --> B{"Bench ready, form valid?"}
  B -- yes --> S{"Summary the same?"}
  S -- yes --> G["Run starts"]
  B -- no --> W["Queue waits"]:::queue
  S -- no --> W
  classDef queue fill:#d9770626,stroke:#c27a0e
```

The queue waits, and says why in amber or red, after a run stopped (**Stopped by you**), failed (**Failed: …**) or ended
**NOT safe**; when the next entry cannot start (**Cannot start: …**); at a hold point (**Held here, as you asked**); and when
the summary differs from the kept one (**What it would run changed since it was queued**, with "Was: …" and "Now: …" lines).

Nothing is dropped. While the queue waits, the card offers **Continue**{.ui} and **Clear the queue**{.ui}. **Continue**{.ui}
checks the bench again and starts the next entry; if the summary still differs, take the entry back with **Edit**{.ui} and add
it again. **Clear the queue**{.ui} drops what waits and the hold points. When more than one run waits it asks first ("2 runs
waiting will be dropped"; **Keep it**{.ui} cancels); with one it clears at once. A run that is going is not touched, and the
queue switches off when it ends. Leaving the project switches the queue off and drops its entries.

### Hold points {#hold-points}

A hold point is a line **Hold here**{.ui} between two entries. The queue waits there and goes on with **Continue**{.ui}, which
also removes the hold point.

![A queue with two hold points](../assets/pictures/queue-holds.png)

- <kbd>H</kbd> on an entry, or **Hold before this run**{.ui} in its **⋯** menu, puts a hold point before it; <kbd>H</kbd> again
  or **Remove the hold before this run**{.ui} takes it away.
- While a queue run goes and at least one run waits, **Hold after this run**{.ui} (<kbd>Ctrl H</kbd>) puts one before the next
  run. The page then says "Holds after run 2 of 5", and **Undo**{.ui} (<kbd>Ctrl H</kbd> again) takes it back.

??? note "Details: hold points"
    A hold point moves and goes like an entry (<kbd>Alt ↑</kbd> <kbd>Alt ↓</kbd>, <kbd>Del</kbd> or its **×**). It is not a
    run, so **3 waiting** does not count it. Two never sit side by side, and they go when no run waits.

### Know when the queue waits while you are away {#queue-tells}

Whenever the queue waits, the window title starts with "Held · " and the taskbar entry asks for attention. A notification
says what happened ("Queue held", with "Run 3 of 5 waits. Held here, as you asked."); it is not sent while NanoApp is the
window in front. When the queue has run at least two runs and ends, a notification "Queue done" ("5 runs") follows in the same
way, unless the queue was emptied with **Clear the queue**{.ui}. A single run is not announced. While a queue run goes the
title starts with "Run 2 of 5 · ", and "Paused · " when it is paused.

**Tell me when the queue holds or ends**{.ui} in [Settings](settings.md#settings) turns the notification off; the title and
the taskbar still change.

Next: [look at your runs](runs.md).
