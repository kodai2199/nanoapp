# Pulses

The **Pulses** experiment sets one channel to each value of a file, one after the other, and reads both channels after
each. The file is yours: a column of voltages in a CSV, Feather or Parquet file. The other channel stays at one value, or
takes several in turn.

!!! abstract "In short"
    Choose the file, check what the app understood, pick the pulsed channel and press **Start**{.ui}. Every value is
    checked before anything is switched on. The run keeps every row, in order.

You need two source-meter channels: a **Gate** and a **Drain**. See [The instruments](instruments.md) and
[Experiments](experiments.md) to connect them and open the page.

## Choose the file {#file}

Under **Pulse file**, press **Choose…**{.ui}. A file is `.csv`, `.txt`, `.tsv`, `.feather`, `.arrow` or `.parquet`, and at
most 10 MB. A file that is not chosen yet reads "Choose a file for “File”"; one that is too big reads, for example,
"pulses.csv is 14 MB, over the 10 MB limit".

NanoApp reads the file at once and fills in the fields under it. Until a file is loaded, only the file field shows.

| Field | What it holds |
|---|---|
| **Column** | The columns of numbers in the file. The app picks one (see below); you can change it. |
| **Header row** | Whether the first row names the columns. CSV only. |
| **Delimiter** | **Comma**, **Semicolon** or **Tab**. CSV only. |
| **Decimal separator** | A point or a comma. CSV only. |

Change one of them and the file is read again with your choice. A new file is read again from scratch.

### How a CSV is read {#csv}

The app looks at the first row. A semicolon or a tab there is the delimiter, else a comma. A file with no header row whose
commas do not split every row alike is one column with decimal commas. The first row is a header unless all its cells are
numbers. Decimal commas are read when the delimiter is not a comma. Every row must have as many fields as the first, or the
file is refused, naming the row.

Some files can be read two ways. `0,5` and `1,5` on two lines, with no header, are one column of decimal commas (0.5 and
1.5 V) when a later row has no comma, and two columns (0 and 1 V, 5 and 5 V) when every row has one. A header such as `Gate voltage, V` with an
unquoted comma is read as two columns. The app does not stop you: check the reading, and change **Delimiter** or
**Decimal separator** if it is wrong.

### Feather and Parquet {#columns}

A Feather or Parquet file has no header row, delimiter or decimal mark, so those three fields stay hidden. A column with an
empty cell is refused.

### Which column {#column}

If the file has one column of numbers, that one. Otherwise the first whose name looks like the pulsed channel (a name
starting with `vg` or containing `gate` for the gate; starting with `vds` or `vd`, or containing `drain` or `bias`, for the drain), else the first column of numbers.
Pick another from the list.

### The preview {#preview}

Under the **Pulse file** field a note says how the file was read, for example "Read as a CSV: semicolons, decimal commas, a
header row. Column Vg (1 of 2), 40 values, 0 to 5 V; first: 0, 5, 0, 5, 0, 5, …". It follows every change you make to the
fields under it. A small drawing beside the fields shows the levels of the file. A long file is thinned to what fits.

![The Pulses form with a file chosen: the note under the file field, the fields under it and the drawing of the levels](../assets/pictures/run-pulses-form.png)

If the file is
refused, the field turns red with the row and the reason, for example "pulses.csv, row 41: '1,2x' is not a number. No row
was skipped." The app never skips a row: a missing, non-numeric or infinite value refuses the whole file. Fix the file, or
change **Column** or a CSV field. A file that is not UTF-8 text is refused ("pulses.csv is not UTF-8 text"), and so is a
CSV whose **Delimiter** and **Decimal separator** are the same ("The delimiter and the decimal separator must differ").

If the file changes on disk after it was read, the field says "changed on disk: read it again" and offers **Read again**{.ui}.
Nothing changes until you press it ([A parameter that is a file](experiments.md#file)).

The note is the same as the first line of [Before this run](#confirm).

## Set up the run {#form}

There are four headings.

**Pulses**

- **Pulsed channel**: **Gate** (the default) or **Drain**.
- **Edges**: **Ramped** or **Direct**. See [Edges](#edges).
- **Wait after each value**: 0.4 s at first, 0 to 86 400 s. The wait starts once the level is set. It is not a pulse width:
  walks and readings add time, and the real times are saved.

**Pulse file**: the file and its fields, as above.

**Other channel**: Vds when the gate is pulsed, Vg when the drain is.

- **Use**: **Fixed** or **Swept**.
- **Value**: the voltage, for **Fixed** (0 V at first).
- **Start**, **Stop** and **Points**: for **Swept** (0 V, 0.01 V, 3 at first). The points are spread evenly from start to stop.
- **Wait after a change**: 0.4 s at first, after the other channel moves to a new value.

**About this run**: name, sample and notes, as for every run ([Name the run](run.md#details)).

### Edges {#edges}

**Ramped** walks to each value in the steps of the channel's limits, as every run does. **Direct** sends the new level in
one command, for a real pulse edge. The first row is always walked to.

A direct edge needs the channel to allow it: set its **Largest direct edge** on the
[instruments](instruments.md#limits). A channel with none set allows no direct edge.

## What the form checks {#checks}

Each problem turns its field red with the reason, and **Start**{.ui} stays off.

- No file, or a file that is refused.
- A level beyond the channel's largest voltage (never more than 200 V): "Row 12, 70 V: beyond the gate's largest voltage,
  60 V". The same for the other channel's value or ends.
- On **Direct**, a jump between two rows larger than the channel's largest direct edge, which turns **Edges** red: "Row 12
  to 13 jumps 10 V; the gate allows direct edges up to 1 V". If the channel has none: "The gate has no direct edges: set one
  on the Instruments page". The last row is not checked against 0 V: the end of the run walks back.
- A sweep with the same start and stop: "A sweep needs two different ends".
- The same channel chosen for the gate and the drain.

Where the form cannot see everything, the run checks again when it starts, before any output is switched on: each channel's
driver is asked about every level and about 0 V, so a level beyond the model's range, or one the current limit does not
allow, ends the run before it begins.

## What the run does {#run}

1. It logs what it is going to do: the pulsed channel, the file, the column and the reading, then each channel's voltage
   source and level.
2. For each value of the other channel: the pulsed channel walks to 0 V, the other channel walks to its value, and the run
   waits the **Wait after a change**.
3. For each row of the file: the pulsed channel goes to the row's value (walked on **Ramped**, one command on **Direct**),
   the run waits, reads both channels and saves one point.
4. At the end, on **Stop** and on an error, both channels walk back to 0 V.

**Stop**{.ui} acts between two steps of a walk and during every wait, and keeps the points taken. **Pause**{.ui} leaves the
outputs where they are, as in every run; the log says so. A reading that is out of range or not a number stops the run.

### The channel's output {#output-check}

A Keithley channel has a switch, **Stop a run if this output switches off**, on the
[instruments](keithley.md#output-check). With it on, the run stops with a message if the output was switched off during the
run, and the other channel walks to 0 V. [Before this run](#confirm) says, for each channel, whether the switch is on.

## Live {#live}

**Live** shows one plot at a time; its tabs above the plot, or <kbd>Alt 1</kbd> to <kbd>Alt 4</kbd>, switch between them. There are four:

- **V_g and i_ds** (with the drain pulsed, **V_ds and i_ds**): the pulsed level on the left axis, i_ds on the right one, against
  the point number.
- **i_g**: the gate current, against the point number.
- The same two, against time, named "…, time": time is when the level was set, from the start of the run.

Each value of the other channel has its own colour. Each plot has **Last points**{.ui}, off at first, with its number (300):
on, the plot draws only the last points and slides along ([Read the plot](run.md#plot)).

![Live during a pulse run: the pulsed level and i_ds against the point number](../assets/pictures/run-pulses-live.png)

The progress line counts points: "41 of 200 points". Under the plot, the readings line shows the last point's values, and
the line beneath it says where the run is in the file: "repeat 2 of 3 · row 41 of 200". With one repeat it reads only
"row 41 of 200". The log names each repeat as it starts.

## The saved data {#data}

The run is saved like any other ([Your runs](runs.md)). Each point has these columns:

| Column | Meaning |
|---|---|
| **Point**, **Repeat**, **Row** | The point's number; which value of the other channel (from 1); which row of the file (from 1). |
| **V_g**, **V_ds** | The levels that were asked. |
| **V_g read**, **V_ds read** | The voltages the channels measure. |
| **i_ds**, **i_g** | The drain and gate currents. |
| **Level set at** | Seconds from the start of the run when the level was set. |

The folder's `inputs` holds a copy of the file, so the run can be read again later. The log names the column and the reading
settings. A CSV and a PNG of each of the four plots are saved as for any run ([Export](runs.md#export)).

## Before this run {#confirm}

**Start**{.ui} (<kbd>Ctrl ↵</kbd>) opens **Before this run**{.ui}. It lists:

- how the file was read, for example "Read as a CSV: semicolons, decimal commas, a header row. Column V_g (2 of 3), 200
  values, −5 to 5 V; first: 0, 5, 0, 5, 0, 5, …";
- the pulsed column, the number of values, their range, and the edges (on **Direct**, the largest jump and the channel's limit);
- the other channel's value or values, and the wait after a change;
- the number of points, the time ("about 3 min", with the wait after each value, plus walks and readings);
- each channel with its instrument model and current limit, for example "Gate: k:a (Keithley 2612), current limit 1 µA";
- for each switch the channels' drivers offer, whether it is on: "Stop a run if this output switches off: on for the gate,
  off for the drain (set on the Instruments page)";
- "Both outputs are switched on, and walked to 0 V at the end, on Stop and on an error".

![The Before this run list of a pulse run: how the file was read, the levels, each channel's model and its output check](../assets/pictures/run-pulses-confirm.png)

<kbd>Ctrl ↵</kbd> starts the run. <kbd>Esc</kbd> or **Cancel**{.ui} starts nothing.
