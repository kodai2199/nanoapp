# A run

A run is one measurement: an experiment started once, with its values, its data, its plot and its log, all saved in a folder of
its own. You make a run from an experiment's page. If you have not seen it yet, read [Experiments](experiments.md) first.

Before you press anything, the page has four parts: **Parameters**{.ui} (the [form](experiments.md#form)), **Details (optional)**{.ui},
the plot, and the instruments the experiment uses. A tag beside the title says where you are: **Ready to configure**{.ui}.

## Details {#details}

**Details (optional)**{.ui} holds three things you may fill in, and none is required:

- **Name**{.ui}: a short name for the run, for example `S12`.
- **Sample**{.ui}: what you measured, for example `chip 4`.
- **Notes**{.ui}: anything else; what is special about this run.

You can search runs later by all three. **Saved as**{.ui} shows the name of the folder where the run will be kept, inside
the project. The name is made of the date and time, the experiment, your **Name**{.ui} and the values of the parameters the
experiment puts in a name, for example `2026-05-21_140213_transfer-curve_S12_vds=0.1V`. The name you see changes only when you
change a value of the form. The folder itself gets the date and time of the moment you press **Start**{.ui}, so the time in the
folder may differ from the one shown before.

Notes are saved when you leave the field. Pressing <kbd>Ctrl ↵</kbd> in **Notes**{.ui} saves them and also starts the run,
the same as <kbd>Ctrl ↵</kbd> anywhere else on the page does.

## Start, Pause and Stop {#start-pause-stop}

1. Check that the bench is ready. If it is not, the line under **Start**{.ui} says why, in red, and may offer a button:
   **Go to the bench**{.ui}, **All outputs to 0 V**{.ui}, **Go to the run**{.ui} or **Prepare**{.ui}.
2. Fill in the form.
3. Press **Start**{.ui}, or press <kbd>Ctrl ↵</kbd>.

Right after the page opens, **Start**{.ui} stays inactive for a moment while NanoApp checks the form; it lights up when the
values are fine.

Some experiments ask you to confirm first. **Start**{.ui} then opens **Before this run**{.ui}: <kbd>Ctrl ↵</kbd> starts, <kbd>↵</kbd> alone does
not, <kbd>Esc</kbd> cancels. See [Before this run](experiments.md#before-run).

A run can be refused because an earlier one left a channel [kept on](bench.md#kept). The line under **Start**{.ui} then says, for
example, "Sources 1 kept on at 0.500 V: zero it on the bench". Go to the bench, press **Zero**{.ui} on the channel and start again.

The tag beside the title goes through **Starting**{.ui} to **Running**{.ui}. While it runs:

- The form is locked. Its card says **Locked while measuring**{.ui}. Only the notes stay editable (**Notes stay editable**{.ui}).
- The bench is locked too. Its cards say **In a run**{.ui}, and you cannot change channels, limits or instruments.
- **Start**{.ui} gives way to **Pause**{.ui} and **Stop**{.ui}.
- The status line at the bottom shows the state and the time, on every section: for example "Running 00:38".

![A run going](../assets/pictures/run-running.png)

**Pause**{.ui} (or <kbd>Space</kbd>, when no text field has the focus) holds the run at its next checkpoint. A checkpoint is a
place the experiment chose where it is safe to wait, so the hold may take a moment. The instruments stay where they are: the page
says, for example, "Paused · gate at 3.000 V". The button becomes **Resume**{.ui}; press it to go on.

**Stop**{.ui} (or <kbd>Ctrl .</kbd>) ends the run at its next checkpoint, and then every output goes to zero: the page says **Stop: outputs
go to zero**. The state goes through **Stopping**{.ui} and **Bringing instruments safe**{.ui}, and the run ends as
**Stopped**{.ui}. The points measured so far are kept. You can stop a paused run too.

You can leave the page while the run goes: press <kbd>1</kbd>, <kbd>2</kbd> or <kbd>3</kbd>, or click another section. A bar at
the top of every screen shows the run: "Running" and the run's name and experiment (for example "Running S12 · Transfer curve"),
then how far it is ("47 of 81 points · 00:38"), then **Show**{.ui} to come back and **Stop**{.ui}. While the run is paused
or stopping, the bar shows that state instead of the points. <kbd>Ctrl .</kbd> stops the run from any section while the bar
shows.

You cannot press **All outputs to 0 V**{.ui} during a run. It is greyed with the reason **In a run**{.ui}. **Stop**{.ui} is the way
to bring the outputs to zero.

If you try to leave the project while a run goes, NanoApp asks: **Stop and leave**{.ui}, or **Stay**{.ui}. If the run would
not end, **Leave anyway**{.ui} closes the project without waiting; the program and the instruments may be left as they are.

## The plot {#plot}

The plot draws the run as it measures, one point at a time. Above it, while the run goes, you see how far it is: for example
"47 of 81 points", the time elapsed, and about how long is left.

- **Reading a point.** Point at the curve, or click the plot and press <kbd>←</kbd> and <kbd>→</kbd>. The point nearest shows its
  two values. <kbd>Home</kbd> and <kbd>End</kbd> go to the first and last point. <kbd>Esc</kbd> ends a reading you started with the keys.
- **Logarithmic scale**{.ui} (<kbd>L</kbd>) draws the vertical axis in logarithms. Useful for currents that change by orders of
  magnitude. A plot that offers a logarithmic horizontal axis too says **Logarithmic y axis**{.ui} and **Logarithmic x axis**{.ui}
  (<kbd>Shift L</kbd>).
- **Several plots.** Some experiments draw more than one, for example current against gate voltage and gate current against gate
  voltage. A chooser above the plot lists them. Press <kbd>Alt 1</kbd>, <kbd>Alt 2</kbd> and so on to switch; see [Several plots](#tabs).

The plot has no zoom. When the run ends, a line under the chooser says how: **Done**{.ui}, **Stopped**{.ui} or
**Stopped by an error**{.ui}, with the number of points, the time and whether the outputs are at zero.

### Several curves on one plot {#curves}

An experiment can draw more than one curve on the same axes, for example the current of the drain and of the gate against the
gate voltage. Each curve has its own colour, and a **legend** to the right lists them: a line and a name.

![Two curves on a logarithmic axis, with the legend on the right](../assets/pictures/run-curves.png)

- Click a name, or move to it with <kbd>↑</kbd> <kbd>↓</kbd> and press <kbd>Space</kbd> or <kbd>↵</kbd>, to **hide** its curve. The
  name fades. Do it again to show the curve.
- Hiding a curve changes only what you see. The data of every curve is still measured and saved.
- When the legend is too long for the card, its last line says how many more there are ("+3 more").
- With two or more curves shown, <kbd>↑</kbd> <kbd>↓</kbd> on the plot move the reading from one curve to the next, and the reading
  says which curve it is.

### A family of curves {#families}

A family is one curve for each value of another column: the output characteristic of a transistor is the drain current against
the drain voltage, one curve for each gate voltage. The experiment says which column; NanoApp draws one curve for each value it meets, and the legend names them ("Vg -10 V", "Vg -5 V", …).

![An output characteristic: one curve for each gate voltage, drawn as the run goes](../assets/pictures/run-family.png)

The curve being measured grows while you watch, and the finished ones stay. Colours repeat after eight, a little darker and then lighter. A family
shows at most 24 curves; the rest are folded into one grey curve called **Others**, so a long series stays readable.

### A map {#maps}

Some experiments measure a value over a grid: the signal of a lock-in as the gate and the bias are swept. The plot is then a **map**:
one cell for each pair of values, painted with the colour of the value. A cell stays empty until its point arrives, so you watch the
map fill in the order the experiment measures, row by row or back and forth.

![A map filling in: the colour bar on the right, the colour scale above](../assets/pictures/run-map.png)

- **The colour bar** at the right gives the range of the values, with its title and unit.
- **Colour scale**: **Linear**{.ui}, **Log**{.ui} or **Symmetric**{.ui}. Linear maps the range evenly. Log helps when the values span
  orders of magnitude; it is off ("Needs a value above zero") until at least one value is above zero, and cells that are zero or
  negative are shown grey, with a note that counts them. Symmetric puts zero in the middle of the bar, which suits values with a
  sign, such as X, Y or a phase.
- **Reading a cell.** Point at a cell: the plot says its two coordinates and its value, or "No value yet" if the point has not come. Or click the map
  and press <kbd>←</kbd> <kbd>→</kbd> <kbd>↑</kbd> <kbd>↓</kbd> to move from cell to cell. <kbd>Home</kbd> and <kbd>End</kbd> go to the first and the last
  column of the row; <kbd>Esc</kbd> lets go of a reading you started with the keys.
- A grid of more than 400 by 400 cells is not drawn; the plot says so, and the data is still saved.

A map goes into **Export as PNG**{.ui} like a line plot (see [Export](runs.md#export)).

### Several plots, as tabs {#tabs}

An experiment may draw several plots, for example X, Y, R and the phase as four maps. A row of tabs above the plot
names them, and <kbd>Alt 1</kbd> to <kbd>Alt 9</kbd> pick the first to the ninth. Everything on this page works on the plot you are looking at.

## The log {#log}

The **Log**{.ui} card lists what was said during the run, in order: the time, who said it, and the words. The word before
the colon says who spoke: `core` is NanoApp itself, `experiment` is the measurement's own code. NanoApp's own lines
are there: the state of the run each time it changes ("State: starting", "State: running", "State: paused",
"State: stopping", "State: making safe", and at the end "State: done", "State: aborted" or "State: failed"), the warnings,
and the errors. A run you stop shows "State: aborted" in the log, while its tag says **Stopped**{.ui}. A warning also tells
you when you chose to work without limits. The experiment says its own lines too, and so may the instrument drivers.
Warnings and errors are lines like the others, and you can show them alone.

The card appears when the run starts and stays after it ends. The lines are also saved with the run, so you can read the
log of an old run in [Runs](runs.md#open).

- **Only warnings and errors**{.ui} hides the others.
- If you scroll up while the run goes, a button tells you how many new lines arrived; press it to jump to the end. <kbd>End</kbd>
  does the same.
- Move to a line with <kbd>↑</kbd> <kbd>↓</kbd> (with <kbd>Shift</kbd> to select several) and press <kbd>Ctrl C</kbd> to copy.
  <kbd>Ctrl A</kbd> selects all of it.

If the card says **The log is empty**, the run has not said anything yet.

## A run that fails {#failed}

A run can fail: the experiment stops with an error, or an instrument stops answering. NanoApp then brings the outputs to zero
and keeps every point measured so far. The tag says **Failed**{.ui}, and under the plot you read **Stopped by an error**{.ui},
the points saved, and whether the outputs are at zero.

![A run that failed](../assets/pictures/run-failed.png)

Press **Details**{.ui} to see the error, the message, the file and the line where it happened. **Copy details**{.ui} puts them on
the clipboard, to send to whoever wrote the experiment. The log has the same story, line by line.

If NanoApp could not bring an output to zero, it says **NOT safe**{.ui} in red: on the result line, in a banner at the top, and
on the bench. Look at the instrument before you do anything else, then press **All outputs to 0 V**{.ui}. See
[When something goes wrong](problems.md#run-problems).

After a failure, or a stop, you can change the form and press **Start**{.ui} again.

## After a run {#after}

The data is saved while the run goes; there is nothing to save by hand. When the run ends you have:

- **Export as…**{.ui} (<kbd>Ctrl E</kbd>): writes the data as **Export as CSV**{.ui}, **Export as Feather**{.ui}, or
  **Export as PNG**{.ui} (the plot). See [Export](runs.md#export).
- **Show in the file manager**{.ui}: opens the run's folder.
- **Open in Runs**{.ui}: opens the run in the [list of runs](runs.md).

For a new user **After each run also write**{.ui} in [Settings](settings.md#settings) has **CSV**{.ui} and **PNG**{.ui} on.
Then the result line says "saved as CSV and PNG", and the run's `exports` folder already holds `points.csv` and the plot as
PNG before you export anything. **Export as…**{.ui} again writes `points (2).csv`, because NanoApp never overwrites a file.
If you turned the switches off, nothing is written there until you export.

## The queue {#queue}

To make several runs one after another, line them up.

1. Fill in the form for the first run and press **Add to queue**{.ui} (<kbd>Ctrl Shift ↵</kbd>).
2. Change the form and add again, as many times as you need. Each entry keeps the values of its moment; a card called **Queue**{.ui}
   lists them in order, with what differs from the entry before ("vds = 0.2 V") and a count (**3 waiting**).
3. Press **Run the queue**{.ui}. It shows when no run is going. NanoApp starts the first entry.

![A queue of runs](../assets/pictures/queue.png)

Each time a run ends as **Done**, NanoApp starts the next entry. The status line says where you are, for example "Run 2 of 5". While
the queue is on, **Start**{.ui} is hidden; **Add to queue**{.ui} says **Adds to the running queue**, and you can still add entries.

When the experiment asks for a confirmation (see [Before this run](experiments.md#before-run)), the queue does not stop to ask for each
entry. It keeps the summary that was made when you added the entry, and shows it under the entry: the first line, and **Show more**{.ui}
opens the rest (**Show less**{.ui} closes them). A series has one summary for all its runs, shown once. The same lines go into the run's record.

![A queue whose entries keep their summaries](../assets/pictures/queue-confirm.png)

Each entry in the list has keys: <kbd>Alt ↑</kbd> <kbd>Alt ↓</kbd> move it, <kbd>Del</kbd> removes it, and <kbd>↵</kbd> (or
**Edit**{.ui}) takes it out of the queue and back into the form, to change and add again. You cannot edit while a run goes.

### One run for each value {#series}

To measure the same thing at many values of one parameter, press **Add a series…**{.ui}. In the dialog:

1. Choose the **Parameter**{.ui}. Only numeric parameters are offered.
2. Type the **Values**{.ui}: a list, `0.1, 0.2, 0.5`, or a range, `0.1:0.5:0.1`, which means from, to, step, with the last value
   included.
3. Read the line under the field: it says how many runs that makes and which values, or what is wrong. A series can have 200 runs
   at most, and each value must be one the experiment accepts.
4. Press **Add**{.ui}.

The queue gets one entry for each value, with the other values and the notes as they stand in the form.

Turn on **Wait for me between runs**{.ui} (off at first) to have the queue wait between each two runs: the line under the field then
reads "3 runs, holding between them", and the series goes in as run, hold, run, hold, run. See [Hold points](#hold-points).

![A series that waits for you](../assets/pictures/series-wait.png)

### When the queue waits {#hold}

The queue goes on only after a run that ended as **Done**. If a run is stopped by you, fails, or ends **NOT safe**, or if the next entry
cannot start (for example, the bench is not ready), the queue waits and says why, in amber or red: **Stopped by you**,
**Failed: …**, **Cannot start: …**. Nothing is dropped. You choose:

- **Continue**{.ui}: look at the bench again, and start the next entry;
- **Clear the queue**{.ui}: drop what waits. NanoApp asks first when more than one entry waits (**Keep it**{.ui} cancels).

To make the queue wait where you choose, put a hold point in it: see [Hold points](#hold-points).

Pressing **Stop**{.ui} while the queue runs stops the run and makes the queue wait, with its entries kept. If you leave the
project, the queue is switched off and its entries are dropped; NanoApp tells you how many before it lets you leave.

### Hold points {#hold-points}

A hold point is a line in the queue, between two runs, that says **Hold here**{.ui}. When the queue reaches it, the queue waits
and says **Held here, as you asked**. Press **Continue**{.ui}: the hold point goes and the next run starts.

![A queue with two hold points](../assets/pictures/queue-holds.png)

- To wait before an entry, press <kbd>H</kbd> on it, or choose **Hold before this run**{.ui} in its **⋯** menu. Press <kbd>H</kbd> again
  (or choose **Remove the hold before this run**{.ui}) to take it away.
- A hold point moves and goes like an entry: <kbd>Alt ↑</kbd> <kbd>Alt ↓</kbd> move it, <kbd>Del</kbd> (or its **×**) removes it.
  It is not a run, so **3 waiting** counts runs only. Two hold points never sit side by side, and when no run waits, the
  hold points go too.
- While a queue runs, **Hold after this run**{.ui} (<kbd>Ctrl H</kbd>), beside **Pause**{.ui} and **Stop**{.ui}, puts a hold
  point at the top of the list, before the next run. The page then says "Holds after run 2 of 5"; **Undo**{.ui}
  (<kbd>Ctrl H</kbd> again) takes it back. It is the same as <kbd>H</kbd> on the first entry.
- **Clear the queue**{.ui} drops the hold points with the runs.

### When you are away from the window {#queue-tells}

Whenever the queue waits, for any reason (a hold point, **Stop**{.ui}, a failure, a run that is not safe, a run that cannot start):

- the window title starts with "Held · ", so the taskbar and the window switcher say it;
- the taskbar entry asks for attention until you come back to the window (it flashes on Windows, bounces on macOS and is marked
  urgent on Linux);
- a notification says what happened, for example "Queue held: Run 3 of 5 waits. Held here, as you asked." Click it to bring
  NanoApp forward. It comes only when NanoApp is not the window in front.

When the queue ends, you get the same, with "Queue done" and the number of runs. A run on its own is not announced. While a run or
the queue goes, the title also tells the state: "Running · ", "Paused · ", "Run 2 of 5 · ", and then the plain title again.

**Tell me when the queue holds or ends**{.ui} in [Settings](settings.md#settings) is on at first. Off, the notification stops; the
title and the taskbar still change.

Next: [look at your runs](runs.md).
