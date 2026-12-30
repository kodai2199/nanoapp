# A run

A run is one measurement: an experiment started once, with its parameters, its data, a plot and a log, saved in a folder of its own. It is
made from the experiment's page; read [Experiments](experiments.md) first.

!!! abstract "At a glance"
    **Start**{.ui} makes one run; **Pause**{.ui} and **Stop**{.ui} act at the next checkpoint, in the title line. **Add to runs queue**{.ui} lines runs
    up, and **Repeat as a series…**{.ui} adds one entry for each value of a parameter. The **Runs queue** is one list, in the title line and in the sidebar, whatever the page. It goes on when a run ends **Done**
    and waits at hold points, at a problem, and at an entry whose run has changed.

## Name the run {#details}

**About this run**{.ui}, in the set-up card and followed by **· optional**{.ui}, has three fields, all optional and all searchable later: **Name**{.ui} (a short name, for example
`S12`), **Sample**{.ui} (`chip 4`) and **Notes**{.ui} (saved when you leave the field). They are saved with the run, and you can edit them later in Runs.

**Saved as**{.ui} shows the name the run's folder will get: the date and time, the experiment, the **Name**{.ui} and the parameters
the experiment puts in the name. Before the start the date and time are shown as `YYYY-MM-DD_hhmmss`, for example
`YYYY-MM-DD_hhmmss_transfer-curve_S12_vds=0.1V`, and the folder is named when **Start**{.ui} is pressed. On a
run, the real name is shown, for example `2026-05-21_140213_transfer-curve_S12_vds=0.1V`, and it does not change. If the name is
taken, the folder gets ` (2)` after it.

## Start, pause and stop {#start-pause-stop}

1. Make the connections and fill in the set-up (see [The experiment's page](experiments.md#page)). If the run cannot start,
   a line next to **Start**{.ui} says why and may offer **Go to the instruments**{.ui}, **All outputs to 0 V**{.ui}, **Go to the run**{.ui} or **Prepare**{.ui}.
   A channel [kept on](instruments.md#kept) by an earlier run also refuses it, unless the experiment uses that channel: the run then takes it over and
   starts from the value it has.
2. Press **Start**{.ui} or <kbd>Ctrl ↵</kbd> (also in **Notes**{.ui}). An experiment with a summary opens
   **Before this run**{.ui} (see [Confirm before a run](experiments.md#before-run)) first. While the [queue](#queue) is on,
   **Start**{.ui} is hidden and <kbd>Ctrl ↵</kbd> is refused.

![A run going](../assets/pictures/run-running.png)

While it runs, **Connections** and **Set up the run** fold into thin rows under the title (**Locked while measuring**{.ui}; only the notes stay editable), and so do the
instruments (**In a run**{.ui}); the status line shows the state and the time on every section ("Running 00:38"). It names a channel the run holds by its role there ("Drain at 0.100 V"), not by what it is wired to. Opened with **Show**{.ui}, **Connections** and **Set up the run** show what the run going was started with, its channels too, not what you have chosen for the next run.

However the run ends (the experiment reaches its end, **Stop**{.ui} or an error), NanoApp then brings every output to zero.
The one exception is a channel the experiment is written to **Keep on**{.ui}: it stays on, where it is, after **Done**{.ui}
and after **Stopped**{.ui}, and the result line names it ("gate kept on at 1.200 V"). **All outputs to 0 V**{.ui}
on the instruments zeroes it afterwards. After **Failed**{.ui} there is no exception: NanoApp tries to bring every channel to
zero, kept ones included.

The page of any other experiment stays free, so the next measurement can be set up meanwhile. Its **Start**{.ui} reads **Add to runs queue**{.ui}:
it lines the run up to follow, with the parameters shown.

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

- **Pause**{.ui} (or <kbd>Space</kbd>, whatever has the focus, unless it is a text field or a dialog or menu is open; also with the run bar's **Stop**{.ui} in focus. <kbd>Space</kbd> never presses **Start**{.ui} or **Stop**{.ui}: click them, or use <kbd>↵</kbd>, except in **Before this run**{.ui}, where it is <kbd>Ctrl ↵</kbd>) works only while the
  run is running. It stops the run at the next checkpoint, a point the experiment chose as safe to wait. The instruments stay where they
  are. **Resume**{.ui} goes on.
- **Stop**{.ui} (or <kbd>Ctrl .</kbd>) works while the run starts, runs or is paused. It ends the run at its next checkpoint,
  and the outputs are brought to zero as described above. The run ends **Stopped**{.ui} with the points measured so far.
- **Done**{.ui}: the experiment reached its end. The chip turns green, **Start again**{.ui} and **Open in Runs**{.ui} appear beside it, and the notes open for writing; the set-up stays as it was, ready to change and run again. **Failed**{.ui}: see [A run fails](#failed). Both, like **Stopped**{.ui},
  come after "Bringing instruments safe".

The run goes on when the page is left. On every other screen a bar at the top shows it ("Running S12 · Transfer curve", "47 of 81
points · 00:38"; while the queue runs, "Run 2 of 5 · Running S12 · Transfer curve"), with **Show**{.ui} to come back and
**Stop**{.ui}; <kbd>Ctrl .</kbd> stops it from any section. The finder
(<kbd>Ctrl F</kbd>) also lists the pause, stop, queue and export commands.

Leaving the project during a run asks **Stop and leave**{.ui} or **Stay**{.ui}; if the run would not end,
**Leave anyway**{.ui} ends the run, brings its outputs to zero and closes the project. An output that cannot be read
back may be left as it is: you are told it is not safe.

## Read the plot {#plot}

**Live**, step 3 of the page, takes the rest of the height and never scrolls. The plot draws the run point by point, with progress, time elapsed and roughly the time left. When the run ends, a line
says **Done**{.ui}, **Stopped**{.ui} or, for a run that failed, **Stopped by an error**{.ui}. It continues with the points,
the duration (for a finished run only), the state of the outputs ("outputs at zero", "gate kept on at 1.200 V", **NOT safe**{.ui}
or "safety not recorded") and whether it was exported ("saved CSV and PNG", **Exporting…**{.ui}). For a failed run it gives the outputs
and "N points saved".

Under the plot a line shows the **live readings**: for each channel in use, the value set and the value measured, updated as the run goes
("set 0.000 V · measured 1.24 pA").

Point at the curve, or click the plot and use <kbd>←</kbd> <kbd>→</kbd>, to read a point.
**Logarithmic scale**{.ui} (<kbd>L</kbd>) puts the vertical axis in logarithms, for currents that span decades. The plot has
no zoom. A plot that follows the last points of a run has **Last points**{.ui} and its number: on, the plot draws only that many
last points and slides along. A plot with a fixed range keeps it while points fall outside; **Fit to data**{.ui} (off at first, so the range holds) fits the axis to the data instead, and a note under the plot counts the points outside, for example "3 points outside the range".
The switches change only what you see. The grid, the axes and the zero lines are drawn behind the data, so no line ever cuts a curve or a marker.

??? note "Details: plot keys"
    <kbd>Home</kbd> and <kbd>End</kbd> go to the first and last point; <kbd>Esc</kbd> ends reading started with the keys. The plot
    also offers a horizontal log axis; the two switches say **Logarithmic y axis**{.ui} and **Logarithmic x axis**{.ui}
    (<kbd>Shift L</kbd>).

### Several curves on one plot {#curves}

An experiment can draw more curves on the same axes, for example drain and gate current against gate voltage, each named in the
**legend** on the right.

![Two curves on a logarithmic axis, legend on the right](../assets/pictures/run-curves.png)

Click a name (or <kbd>↑</kbd> <kbd>↓</kbd> and <kbd>↵</kbd>; <kbd>Space</kbd> too, when no run goes) to hide its curve; again to show it. Every curve is
still measured and saved. <kbd>↑</kbd> <kbd>↓</kbd> on the plot move the reading from curve to curve.

### A family of curves {#families}

A family is one curve per value of another column: the output characteristic of a transistor is the drain current against the
drain voltage, one curve per gate voltage. NanoApp draws a curve for each value it meets and the legend names them
("Vg -10 V", "Vg -5 V", …).

![An output characteristic: one curve for each gate voltage, drawn as the run goes](../assets/pictures/run-family.png)

A family keeps every curve drawn, while the run goes and after it (up to 200; the rest are folded into one grey curve, **Others**). Past eight curves the colours come again, darker and then lighter.

### A map {#maps}

An experiment that measures a value over a grid, such as a lock-in signal while gate and bias are swept, gets a **map**: one
cell for each pair of values, coloured by the value (a colour bar on the right), filling in the order of the measurement.

![A map filling in: colour bar on the right, colour scale above](../assets/pictures/run-map.png)

The **Colour scale**: **Linear**{.ui} divides the range evenly; **Log**{.ui} suits values over decades (cells at zero or below are
grey and counted); **Symmetric**{.ui} puts zero in the middle of the bar, for signed values such as X, Y or phase. Point at a cell,
or click the map and use the arrow keys, to read it. A grid of more than 4 000 000 cells in all (2000 × 2000) is not drawn ("This grid has too many cells to draw"), but the data are saved.
A map goes into **Export as PNG**{.ui} like a line plot (see [Export](runs.md#export)).

### Several plots, in tabs {#tabs}

An experiment may draw several plots, for example X, Y, R and phase as four maps, named by tabs above the plot;
<kbd>Alt 1</kbd> to <kbd>Alt 9</kbd> pick one.

## Read the log {#log}

The **Log**{.ui} card, last on the page and without a number, appears when the run starts and is saved with it, so [Runs](runs.md#open) shows the log of an old
run. Each line has a time, who spoke (`core` is NanoApp, `experiment` the measurement's own code) and words: every
change of state, warnings and errors. **Only warnings and errors**{.ui} hides the other lines. <kbd>End</kbd> jumps to the
end, <kbd>Ctrl C</kbd> copies selected lines.

??? note "Details: the state lines in the log"
    NanoApp's state lines are in English: "State: starting", "State: running", "State: paused", "State: stopping", "State: making
    safe", then "State: done", "State: stopped" or "State: failed". A run you stopped logs "State: stopped", as its tag
    says **Stopped**{.ui}.

## A run fails {#failed}

A run fails when the experiment raises an error, its program stops, an instrument stops answering, or the data cannot be
saved. It also fails when an output cannot be brought to zero at the end: then even a run that was stopped or had finished is
**Failed**{.ui} and **NOT safe**{.ui}. NanoApp keeps every point measured and tries to bring every output to zero, a channel
set to **Keep on**{.ui} included. An instrument it cannot reach is reported **NOT safe**{.ui}. The tag says **Failed**{.ui}.

![A run failed](../assets/pictures/run-failed.png)

**Details**{.ui} shows the error, the file and the line; **Copy details**{.ui} puts them on the clipboard for the
author of the experiment.

If an output could not be brought to zero, the tag says "Failed · NOT safe" and **NOT safe**{.ui} shows in red on the result
line, in the banner and on the instruments. Look at the instrument first, then press **All outputs to 0 V**{.ui}; see [When something goes wrong](problems.md#run-problems).
After a failure or a stop, change the set-up and press **Start**{.ui} again.

## After a run {#after}

The data are saved as the run goes. Then:

- **Export as…**{.ui} (<kbd>Ctrl E</kbd>) writes **Export as CSV**{.ui}, **Export as Feather**{.ui} or **Export as PNG**{.ui}
  (the plot); see [Export](runs.md#export);
- **Show in the file manager**{.ui} opens the run's folder;
- **Open in Runs**{.ui} opens it in the [list of runs](runs.md).

??? note "Details: the run's folder and automatic exports"
    The folder holds `run.json` (the record), `points.jsonl`, `log.jsonl`, `inputs/` (a copy of each
    [file parameter](experiments.md#file)) and `exports/`.

    For a new user **After each run also write**{.ui} in [Settings](settings.md#settings) has **CSV**{.ui} and **PNG**{.ui}
    on: the result line says "saved CSV and PNG" and `exports` already holds `points.csv` and the plot.
    **Export as…**{.ui} again writes `points (2).csv`, since NanoApp never overwrites a file. If the switches are off,
    nothing is written until you export.

## The runs queue {#queue}

The runs queue runs runs one after another. Each entry is a copy of the set-up at the moment it was added; a hold point is a
line between two entries where the queue waits.

```mermaid
flowchart LR
  subgraph Q["Runs queue · 3 waiting"]
    A["Entry 1"] --> B["Entry 2"] --> H["Hold here"]:::queue --> C["Entry 3"]
  end
  Q --> R["Run"]
  classDef queue fill:#d9770626,stroke:#c27a0e
```

### Where the queue is {#queue-where}

The queue has one list, and it is the same everywhere. Whenever it holds anything, you see it twice:

- in the **title line**, a chip, **Runs queue · 2 of 5 · 3 waiting**, on every page;
- in the **sidebar**, under the three steps, the line **Runs queue · 2 of 5** (or "3 waiting" before the first run starts). Below about 1100 px
  the sidebar folds to the three icons and the line becomes just "2 of 5".

A click on the chip or on the line opens the list, which shows the run in progress, the runs done and the runs waiting, each one with its
buttons to move it and to remove it. <kbd>Esc</kbd> closes it. The list also has **Hold after this run**{.ui} and **Add another run…**{.ui}.

![The runs queue list: one run going, two waiting, a hold between them](../assets/pictures/queue.png)

### Add runs to the queue {#queue-add}

1. Make the set-up and press **Add to runs queue**{.ui} (<kbd>Ctrl Shift ↵</kbd>), at the foot of **Set up the run**.
2. Change the set-up and add again. The list shows each entry with what differs from the one before
   ("vds = 0.2 V") and the count (**3 waiting**). A waiting run keeps the channels it was added with: when they are no longer the ones confirmed for its experiment, its row names them.
3. Press **Run the queue**{.ui}, shown when no run is going.

After each run ends **Done**, the next entry starts ("Run 2 of 5"). Entries can still be added while the queue is on.
<kbd>Alt ↑</kbd> <kbd>Alt ↓</kbd> move an entry, <kbd>Del</kbd> removes it, <kbd>↵</kbd> (or **Edit**{.ui}) takes it back
into the set-up to change and add again. While a run goes the set-up is locked, so the entry stays where it is. A step of a series over the temperature cannot be edited, as the set-up holds no temperature: remove it and add the series again. If the set-up refuses an entry, it cannot always be put back: "The entry could not be put back
into the queue and is lost" means it is gone and has to be added again from the page.

An experiment's [summary](experiments.md#before-run) is made when the entry is added, so the queue does not stop to
ask; it shows under the entry and goes into the run's record. Before an entry starts, the queue asks the experiment
again: see [When the queue waits](#hold).

![A queue whose entries keep their summaries](../assets/pictures/queue-confirm.png)

### Queue a run while one is going {#queue-during}

You do not have to wait for a run to end to prepare the next one. There are three ways:

- **＋ Queue another run**{.ui}, on the folded **Set up the run** row of the page that is running, opens just below it an **editable
  copy** of the next run. It is amber and shows "was …" beside each value you change. Nothing is queued until you press **＋ Add to runs queue**{.ui}
  in it; **Cancel**{.ui} closes it. If the connections of this copy are not confirmed, **Open the next-run sheet**{.ui} leads to their card and to **Confirm connections**{.ui}.
- **Add another run…**{.ui} in the queue list, from any page, opens a side sheet, "Next run · Transfer curve", over the right half of the window (over
  the whole page on a narrow window). It has a box to choose the experiment, the same **Connections**{.ui} card as the page, the same set-up and **Add to runs queue**{.ui}, which waits until the connections shown there are confirmed.
- On the page of any other experiment, while a run is going, the main button reads **Add to runs queue**{.ui} instead of Start.

A run of another experiment added while a run goes starts by itself once that run ends **Done**. It waits for **Run the queue**{.ui}
when that run is stopped or fails, or when other runs were already waiting. Another run of the experiment that goes always waits for
**Run the queue**{.ui}.

### One entry for each value {#series}

**Repeat as a series…**{.ui} measures the same thing at several values of one parameter. The button is off when the experiment has no numeric parameter.

```mermaid
flowchart LR
  S["Series: vds = 0.1, 0.2, 0.5"]:::queue --> A["Entry · vds = 0.1 V"]
  S --> B["Entry · vds = 0.2 V"]
  S --> C["Entry · vds = 0.5 V"]
  classDef queue fill:#d9770626,stroke:#c27a0e
```

1. Choose the **Parameter**{.ui}. The list holds the experiment's numeric parameters (number and whole number); fields of
   channel lines, such as the **Start** of a source, are not offered.
2. Type the **Values**{.ui}: a list, `0.1, 0.2, 0.5` (separated by `;` where a decimal comma is used), or a range
   `0.1:0.5:0.1` (from, to, step). The last value is included only if the steps reach it exactly: `0.1:0.5:0.15` gives 0.1, 0.25
   and 0.4. A line under the field says how many runs it makes (at most 200), or what is wrong.
3. Press **Add**{.ui}, on only while the line shows no problem. The dialog closes once the series is in the queue. If the
   experiment or the instruments still refuse a value, it stays open and says why, and nothing is added: a series goes in
   whole or not at all.

**Wait for me between runs**{.ui} (off at first) puts a hold point between every two runs: run, hold, run, hold, run.

![A series that waits for you](../assets/pictures/series-wait.png)

### Repeat queued runs as a series {#series-repeat}

**Repeat as a series…**{.ui} on the page repeats the set-up in front of you. A repeat of runs that are already in the queue, even of several experiments
at once, makes a series of queued runs: the entries are filled in the usual way and added, so no second set-up
opens.

1. Choose the runs. Click one, then <kbd>Shift</kbd> and click another to take all between, or <kbd>Ctrl</kbd> and click to
   add or take out one. From the keyboard, <kbd>Shift ↑</kbd> <kbd>Shift ↓</kbd> extend the choice and <kbd>Ctrl A</kbd>
   takes every waiting run. A hold point is never chosen, and a plain click goes back to one run.
2. Press <kbd>S</kbd>, or choose **Repeat as a series…**{.ui} in the **⋯** menu of a chosen run. With no choice, it repeats the
   run you are on.
3. The dialog is the one of **Repeat as a series…**{.ui}. The **Parameter**{.ui} list offers the values every chosen run has (for
   example `vds` of the output curve and the transfer curve), and **Temperature** when the instruments have a temperature
   controller. **Values**{.ui} and **Add**{.ui} work as above.
4. The chosen runs are replaced by one block for each value, in order: runs A and B over 0.1 and 0.2 become A at
   0.1, B at 0.1, A at 0.2, B at 0.2. The line under the field counts both ("That makes 4 runs in 2 steps: 0.1, 0.2"), and a
   series holds at most 200 runs in all.

**Wait for me between steps**{.ui} puts a hold point between blocks (it reads **Wait for me between runs**{.ui} when each
block is one run).

In the list the rows stay ordinary rows (move, edit, remove, hold points). Each series has a band beside its rows and a
heading above them, "Series 1 · step 3 of 30, 80 K". **Remove**{.ui} in the **⋯** menu of the heading removes the rows of that
series that are still waiting; a run that is going is not touched.

### A series over temperature {#series-temperature}

With the **Temperature** parameter, the dialog also asks what each step waits for: the **Tolerance (K)**{.ui} (in K, 0.1 at
first), the **Dwell (s)**{.ui} (in s, 60) and the **Time limit (s)**{.ui} (in s, 1800, that is 30 minutes), which must be longer than the dwell. They belong to the series.

The dialog also has a row **Controller**: the temperature controller the series drives. It is chosen and confirmed like
any [connection](experiments.md) of a run: pick its channel and press **Confirm connections**{.ui}; **Add**{.ui} stays off until then, also when
there is only one controller. The choice is saved with the project, for each experiment. A controller that is replaced by another
instrument must be confirmed again, and a step already waiting in the queue does not drive the new one. A channel without its
limits is said on the row, as in a run: **Add**{.ui} stays off until they are set on the Instruments page, or you accept working
without them.
Each step first sets the controller to the step's value, at the **Maximum rate**{.ui} of its channel and never above its
**Maximum temperature**{.ui}, and reads the temperature about once a second. The step's runs start once the set point has arrived and the temperature has
stayed within the tolerance of the value for the dwell; if it leaves, the count starts again. While it waits, the queue says so
("Reaching 80 K: 79.6 K now"). No run and no folder is made for the wait. The controller stays on that value through the
step's runs, through a held or stopped queue and after the series, until you set it or zero it on the instruments (see
[A channel kept on](instruments.md#kept)).

**Stop**{.ui} works during the wait: the set point stays where it is, even half way there, and the queue is held with the step's first run still waiting
(**Clear the queue**{.ui} leaves the set point where it is too); **Hold after this run**{.ui} makes the queue wait once that run has ended.
If the temperature does not settle within the time limit, the queue waits as for a failed run (see [When the queue waits](#hold))
and says "79.2 K, not within 0.1 K of 80 K after 30 min"; the runs of that step stay in the queue.
**Continue**{.ui} sets the controller and waits again; **Remove**{.ui} takes a run out of the queue, and
the other runs of its step still wait for the step's temperature. They wait for the dwell again only if the temperature has moved away, or somebody has set the controller in between.
If somebody sets, stops or connects it again while the queue waits for the temperature, if it refuses a set point, or if **All outputs to 0 V**{.ui} is pressed, the queue is put on hold.

In [Runs](runs.md) a run of a series says its place in its tag, "Series, step 3 of 30, 80 K". Select them and
press <kbd>C</kbd> to [compare](analyse.md#compare) them: one curve for each step, coloured by the value of the step.

### When the queue waits {#hold}

The queue goes on only after a run has ended **Done**. At an entry's turn it checks that the instruments are ready, that the form is
still valid, and that the summary is the one kept when the entry was added.

```mermaid
flowchart LR
  T["Entry's turn"] --> B{"Instruments ready, form valid?"}
  B -- yes --> S{"Summary the same?"}
  S -- yes --> G["Run starts"]
  B -- no --> W["Queue waits"]:::queue
  S -- no --> W
  classDef queue fill:#d9770626,stroke:#c27a0e
```

The queue waits, and says why in amber or red, after a run stopped (**Stopped by you**), failed (**Failed: …**) or ended
**NOT safe**; when the next entry cannot start (**Cannot start**); at a hold point (**Held here, as you asked**); and when the
summary differs from the kept one (**What it would run changed since it was queued**, with "Was: …" and "Now: …" lines).

Nothing is dropped. While the queue waits, the list offers **Continue**{.ui} and **Clear the queue**{.ui}. **Continue**{.ui}
checks the instruments again and starts the next entry. When it waited because the summary differs, **Continue**{.ui} also accepts
the lines shown: the run starts with them, and they go into its record. If they change once more, the queue waits again. **Clear the queue**{.ui} drops the waits and the hold points. When more than one run waits it asks first ("2 runs
waiting will be dropped"; **Keep it**{.ui} cancels); one is cleared at once. A run that is going is not touched, and the
queue switches off when it ends. Leaving the project switches the queue off and drops its entries.

### Hold points {#hold-points}

A hold point is a line, **Hold here**{.ui}, between two entries. The queue waits there and goes on with **Continue**{.ui},
which also removes the hold point.

![A queue with two hold points](../assets/pictures/queue-holds.png)

- <kbd>H</kbd> on an entry, or **Hold before this run**{.ui} in its **⋯** menu, puts a hold point before it; <kbd>H</kbd> again
  or **Remove the hold before this run**{.ui} takes it away.
- While a queue run goes and at least one run waits, **Hold after this run**{.ui} (<kbd>Ctrl H</kbd>), in the title line or in the list, puts one before the next
  run. The page then says "Holds after run 2 of 5", and **Undo**{.ui} (<kbd>Ctrl H</kbd> again) takes it back.

??? note "Details: hold points"
    A hold point moves and goes like an entry (<kbd>Alt ↑</kbd> <kbd>Alt ↓</kbd>, <kbd>Del</kbd> or its **×**). It is not a
    run, so **3 waiting** does not count it. Two never sit side by side, and they go when no run waits.
    A run that is moved trades places with the next run; the hold points stay where they are.

### Know when the queue waits while you are away {#queue-tells}

Whenever the queue waits, the window title starts "Held · " and the taskbar entry asks for attention. A notification
says what happened ("Queue held", "Run 3 of 5 waits. Held here, as you asked."); it is not sent while NanoApp is the
window in front. When a queue run of at least two runs ends, a notification "Queue done" ("5 runs") follows in the same
way, unless the queue was emptied with **Clear the queue**{.ui}. A single run is not announced. While a queue run goes the
title starts "Run 2 of 5 · ", and "Paused · " when it is paused.

**Tell me when the queue holds or ends**{.ui} in [Settings](settings.md#settings) turns the notification off; the title and the
taskbar still change.

Next: [look at your runs](runs.md).
