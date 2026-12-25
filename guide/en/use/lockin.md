# The lock-in measurement

!!! abstract "At a glance"
    **Lock-in measurement** is one experiment for everything a lock-in amplifier does in the lab: any mix of **sources**
    (SINE OUT, AUX OUT, the reference frequency, Keithley channels) and **readings** (the lock-in's X, Y, R and θ, AUX IN,
    Keithley channels, a multimeter), as a single point, a sweep along one axis or a map over two. You wire what you have,
    set the run and press **Start**{.ui}. It needs the SR830 and, if you use them, the 34401A or a Keithley (see
    [The instruments](instruments.md#sr830)).

Nothing is reset or switched on by the experiment itself: a channel you do not pick is not touched, and the sensitivity,
reserve, coupling and ground of the SR830 stay as you set them on its front panel.

## Connections {#wires}

The first card, **Connections**{.ui}, has a line for each kind of channel the experiment can use. Every one is optional,
and a run needs at least one source or one reading. Some take one channel (**Lock-in**, **SINE OUT**), some a list
you add to (**AUX OUT**, up to four; **Keithley sources**; **Keithley meters**; **AUX IN**, up to four;
**Multimeters**). The way to choose and add channels is in [Connections](experiments.md#connections).

Each channel you pick brings its own settings under it, in a box of its own titled by the channel. A box narrow enough to
fit half the card stands beside another one.

![The connections of the lock-in measurement: the lock-in reading, two AUX OUT and an AUX IN, each with its settings](../assets/pictures/run-lockin-wires.png)

- **A source** (SINE OUT, AUX OUT, a Keithley source) has **Use as**: **Fixed** sets one **Value**; **Inner axis**
  steps it from **Start**{.ui} to **Stop**{.ui} in **Points**{.ui}, fastest; **Outer axis** takes one step for each row of a map.
  **At the end**{.ui} (where the channel offers it) says whether it goes back to 0 V or is kept on.
  **Settling time** is the wait after this source is set, before anything else; **Sample/source ratio** says how much a
  divider between source and sample takes off (1 when direct), and the run then also records the voltage on the sample.
- **The lock-in** has **Column name** (the channel's own name when empty), **Read** with the boxes **X**, **Y**, **R**
  and **θ** (tick at least one; an unticked quantity gets no column; X and Y are read at the same instant), and
  **Convert the reading**.
- **A Keithley source** can also read: **Read the current** and **Read the voltage**, each with a column name.
  **A Keithley meter** is a channel used only to measure, with **Meter mode**: voltmeter, ammeter or read as it is (see
  [Keithley source meters](keithley.md#meter)).
- **An AUX IN** and **a multimeter** have a **Column name**; a multimeter also has **Measure** (DC or AC voltage) with its
  **NPLC** or **AC bandwidth**.

??? note "Details: converting a reading"
    **Convert the reading** turns a voltage into the physical signal. **SR570 current amplifier** takes the **SR570 sensitivity** (A/V) and **SR570 polarity** you typed on the amplifier; **Voltage divider or gain** takes a **Gain multiplier**. NanoApp never controls an SR570: you only say what it is set to. The converted value goes in the
    column and the raw reading beside it, in a column ending in `_raw`. A current reading (a Keithley current, or the lock-in on
    a current input) is not converted, and an AC reading has no **Voltage zero** or offset: those fields are not offered.

## Set up the run {#setup}

The second card has three headings:

- **Sequence**: **Single point** (no axis), **1D sweep** (exactly one source on **Inner axis**) or **Serpentine map**
  (one inner and one outer; the outer axis steps once for each row, and the inner runs forward and back on alternate
  rows). **Wait before readings** is counted after the last source of the point is set.
- **Detection**: **Lock-in input** (A, A − B, or I at 1 MΩ or 100 MΩ), **Time constant** and **Filter slope**.
  A current input reads on connector A, and X, Y and R are then in amperes while AUX IN stays in volts. The run is refused
  if the SR830 picks another input than the one you asked for.
- **Reference**: **Frequency use** (**Fixed**, **Inner axis** or **Outer axis**), then **Frequency** for a
  fixed one, or **Start**{.ui}, **Stop**{.ui}, **Points**{.ui} and **Settling time** on an axis; and **Harmonic**. The frequency
  counts as a source: it can be the axis of a sweep. Harmonic × frequency may not pass 102 kHz.
  If the reference is switched to external on the SR830's panel after a frequency was set, the kept value and the
  frequency column still show the value set.

The reference fields are always there. With no lock-in picked, they are not used, and **What it will do**{.ui} says so.

![The lock-in measurement: Sequence, Detection and Reference with the frequency on the inner axis](../assets/pictures/run-lockin-form.png)

The form checks itself as you type, and each problem turns its field red with the reason: a sweep with no source on the
inner axis ("A 1D sweep needs one source on Inner axis: set one, or choose Single point."), a source swept between two equal
values, two readings with the same column name, a conversion on a current, SINE OUT outside 4 mV to 5 V. **Start**{.ui} stays off
until all are right.

## What the run shows {#result}

Before the first point the log says the state of every channel you picked and of the SR830's SINE OUT and four AUX OUTs, and
what the SR830 reports back after the reference is set. Each point is then one row. It holds the frequency, each source as
asked and as read back (the second column ends in `_read`), the sample's voltage when a ratio is set, and each reading by its
name: the lock-in's as the name followed by `_X`, `_Y`, `_R` and `_phase`, a Keithley's with `_V` or `_I`. A reading that is
converted also has its `_raw` column.

- A **single point** has no plot: its values are on the readings line.
- A **1D sweep** plots each reading against the inner axis: X and Y together, then R and θ, then the others.
- A **map** draws a map of R, X and θ (and of each other reading) over the two axes, filling cell by cell.

If the SR830 reports an overload (input, filter or output) the log says so with the number of the point, and the run goes on.
When the run ends, a source set to **Zero**{.ui} goes back to 0 V, as in any run; the lock-in's reference stays at its last
frequency. See [A run](run.md).
