# A run

A run is one measurement: an experiment started once, with its values, data, plot and log, saved in a folder of its own. It is
made from an experiment's page; read [Experiments](experiments.md) first for the form.

!!! abstract "At a glance"
    **Start**{.ui} makes one run; **Pause**{.ui} and **Stop**{.ui} act at the next checkpoint. **Add to queue**{.ui} lines runs
    up, and **Add a series…**{.ui} adds one entry per value of a parameter. The queue goes on after each run that ends **Done**
    and waits at hold points, after a problem, and when what an entry would run has changed.

## Name the run {#details}

**Details (optional)**{.ui} has three fields, all optional and all searchable later: **Name**{.ui} (a short name, for example
`S12`), **Sample**{.ui} (`chip 4`) and **Notes**{.ui} (saved when the field is left).

**Saved as**{.ui} shows the run's folder: date and time, experiment, **Name**{.ui} and the parameters the experiment puts
in a name, for example `2026-05-21_140213_transfer-curve_S12_vds=0.1V`. The time is that of the press on **Start**{.ui}.

## Start, pause and stop {#start-pause-stop}

1. Fill in the form. If the run cannot start, a red line under **Start**{.ui} says why and may offer **Go to the bench**{.ui},
   **All outputs to 0 V**{.ui}, **Go to the run**{.ui} or **Prepare**{.ui}. A channel [kept on](bench.md#kept) by an earlier
   run also refuses it.
2. Press **Start**{.ui} or <kbd>Ctrl ↵</kbd> (also in **Notes**{.ui}). An experiment with a summary opens
   **Before this run**{.ui} (see [Confirm before the run](experiments.md#before-run)) first.

![A run going](../assets/pictures/run-running.png)

While it runs, its form is locked (**Locked while measuring**{.ui}; only the notes stay editable) and so is the bench
(**In a run**{.ui}); the status line shows the state and the time on every section ("Running 00:38"). **Stop**{.ui} is
the way to zero the outputs.

The form of any other experiment stays free, so the next measurement can be set up meanwhile. Its **Start**{.ui} waits
for the run to end; **Add to queue**{.ui} (or <kbd>Ctrl ↵</kbd>) lines it up to follow, with the parameters shown.

```mermaid
flowchart LR
  A["Starting"] --> B["Running"]
  B <--> C["Paused"]
  B --> D["Done"]
  B --> E["Stopping"]
  E --> F["Bringing instruments safe"]
  F --> G["Stopped"]
  B --> H["Failed"]
```

- **Pause**{.ui} (or <kbd>Space</kbd>) stops the run at its next checkpoint, a point the experiment chose as safe to wait.
  Instruments stay where they are. **Resume**{.ui} goes on.
- **Stop**{.ui} (or <kbd>Ctrl .</kbd>) ends the run at its next checkpoint, then brings every output to zero. The run ends
  **Stopped**{.ui} with the points measured so far.
- **Failed**{.ui}: see [A run that fails](#failed). **Done**{.ui}: the experiment reached its end.

The run goes on when its page is left. A bar at the top of every screen shows it ("Running S12 · Transfer curve", "47 of 81
points · 00:38"), with **Show**{.ui} to come back and **Stop**{.ui}; <kbd>Ctrl .</kbd> stops from any section. The finder
(<kbd>Ctrl F</kbd>) also lists pause, stop, queue and export commands.

Leaving the project during a run asks **Stop and leave**{.ui} or **Stay**{.ui}; if the run would not end,
**Leave anyway**{.ui} closes the project and may leave the instruments as they are.

## Read the plot {#plot}

The plot draws the run point by point, with progress, time elapsed and roughly the time left. When the run ends, a line
says **Done**{.ui}, **Stopped**{.ui} or **Stopped by an error**{.ui}, with the points, the time and whether the outputs
are at zero.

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

A family shows at most 24 curves; the rest are folded into one grey curve, **Others**.

### A map {#maps}

An experiment that measures a value over a grid, such as a lock-in signal while gate and bias are swept, gets a **map**: one
cell per pair of values, coloured by the value (colour bar on the right), filling in the order of the measurement.

![A map filling in: the colour bar on the right, the colour scale above](../assets/pictures/run-map.png)

**Colour scale**: **Linear**{.ui} divides the range evenly; **Log**{.ui} suits values over decades (cells at zero or below
are grey and counted); **Symmetric**{.ui} puts zero mid-bar, for signed values such as X, Y or a phase. Point at a cell,
or click the map and use the arrow keys, to read it. A grid over 400 by 400 cells is not drawn, but the data is saved.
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
    safe", then "State: done", "State: aborted" or "State: failed". A run that is stopped logs "State: aborted" while its tag
    says **Stopped**{.ui}.

## A run that fails {#failed}

A run fails when the experiment errors or an instrument stops answering. NanoApp brings the outputs to zero and keeps every
point measured. The tag says **Failed**{.ui}.

![A run that failed](../assets/pictures/run-failed.png)

**Details**{.ui} shows the error, the file and the line; **Copy details**{.ui} puts them on the clipboard for the
author of the experiment.

If an output could not be brought to zero, **NOT safe**{.ui} shows in red on the result line, in a banner and on the bench. Look
at the instrument first, then press **All outputs to 0 V**{.ui}; see [When something goes wrong](problems.md#run-problems).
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
into the form to change and add again.

An experiment with a [summary](experiments.md#before-run) gets it made when the entry is added, so the queue does not stop to
ask; it shows under the entry and goes into the run's record. Before the entry starts, the queue asks the experiment
again: see [When the queue waits](#hold).

![A queue whose entries keep their summaries](../assets/pictures/queue-confirm.png)

### One entry for each value {#series}

**Add a series…**{.ui} measures the same thing at many values of one parameter, or of one setting of a channel block.

```mermaid
flowchart LR
  S["Series: vds = 0.1, 0.2, 0.5"]:::queue --> A["Entry · vds = 0.1 V"]
  S --> B["Entry · vds = 0.2 V"]
  S --> C["Entry · vds = 0.5 V"]
  classDef queue fill:#d9770626,stroke:#c27a0e
```

1. Choose the **Parameter**{.ui}: a numeric parameter, or a numeric setting of a channel block, such as the **Start**{.ui}
   or **Stop**{.ui} of a source.
2. Type the **Values**{.ui}: a list, `0.1, 0.2, 0.5` (with `;` where the decimal comma is used), or a range `0.1:0.5:0.1`
   (from, to, step, last value included). The line under the field says how many runs that makes (at most 200), or what is wrong.
3. Press **Add**{.ui}. If the experiment refuses any value, nothing is added and the dialog says which.

**Wait for me between runs**{.ui} (off at first) puts a hold point between each two runs: run, hold, run, hold, run.

![A series that waits for you](../assets/pictures/series-wait.png)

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

Nothing is dropped. **Continue**{.ui} checks the bench again and starts the next entry; if the summary still differs, take
the entry back with **Edit**{.ui} and add it again. **Clear the queue**{.ui} drops what waits and the
hold points (**Keep it**{.ui} cancels). Leaving the project switches the queue off and drops its entries.

### Hold points {#hold-points}

A hold point is a line **Hold here**{.ui} between two entries. The queue waits there and goes on with **Continue**{.ui}, which
also removes the hold point.

![A queue with two hold points](../assets/pictures/queue-holds.png)

- <kbd>H</kbd> on an entry, or **Hold before this run**{.ui} in its **⋯** menu, puts a hold point before it; <kbd>H</kbd> again
  or **Remove the hold before this run**{.ui} takes it away.
- While a queue runs, **Hold after this run**{.ui} (<kbd>Ctrl H</kbd>) puts one before the next run; **Undo**{.ui} takes it back.

??? note "Details: hold points"
    A hold point moves and goes like an entry (<kbd>Alt ↑</kbd> <kbd>Alt ↓</kbd>, <kbd>Del</kbd> or its **×**). It is not a
    run, so **3 waiting** does not count it. Two never sit side by side, and they go when no run waits.

### Know when the queue waits while you are away {#queue-tells}

Whenever the queue waits, the window title starts with "Held · ", the taskbar entry asks for attention and a notification
says what happened ("Queue held: Run 3 of 5 waits. Held here, as you asked."), when NanoApp is not in front. The same
happens when the queue ends ("Queue done"). A single run is not announced.

**Tell me when the queue holds or ends**{.ui} in [Settings](settings.md#settings) turns the notification off; the title and
the taskbar still change.

Next: [look at your runs](runs.md).
