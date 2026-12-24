# Keithley source meters

NanoApp drives the Keithley 2400, 2420, 6430 and 2612 source meters over GPIB, through the `keithley` plugin that ships
with the app. This page is for the person who wires one to the instruments: how to connect it, the current limit every run
sends it, what each model allows, and the rules the driver keeps so that a device on the instrument is never surprised.

!!! abstract "In short"
    Connect over GPIB with a VISA library installed, set the **Current limit (compliance)**{.ui} of each channel on
    the instruments (it is **1 µA** until you do), and know that NanoApp never resets the instrument: a run leaves the output
    on at 0 V.

## Connect a Keithley {#connect}

The driver talks to the instrument through VISA, so the computer needs a way to reach GPIB: a GPIB adapter and, for
Windows, NI-VISA with the adapter's driver. Without NI-VISA the plugin falls back to `pyvisa-py`, which reaches a
GPIB adapter only where its own GPIB support is installed (on Linux, linux-gpib); a computer with neither finds no
instrument and says nothing else is wrong.

1. Switch the instrument on and check its GPIB address on its front panel.
2. On the instruments, press **Add instrument**{.ui}. The search lists the GPIB instruments VISA sees and keeps the Keithleys
   the plugin knows, each as "Keithley 2400, serial 1234567". Choose one.
3. A Keithley that is not found (a USB or LAN link, a search that found nothing) is added **By address**{.ui}:
   pick **Model**{.ui}, type the VISA address as it is written (`GPIB0::24::INSTR`) and press **Add**{.ui}
   ([Add an instrument](instruments.md#add-instrument)).

A 2400, 2420 or 6430 has one channel, `out`; a 2612 has two, `a` and `b`, which are configured and limited
independently.

### The instrument speaks 488.1 {#mode}

A 2400-family instrument can answer in two languages: **SCPI**, which the driver uses, and the older 488.1 mode. In
488.1 mode the search still finds it, but marks it unusable: "Keithley 2400, serial 1234567 (488.1 mode: switch it to
SCPI in MENU › COMMUNICATION)". Do as it says on the instrument's front panel, switch it off and on again if the menu
asks, and press **Search again**{.ui}.

If the instrument does not answer at all, see [An instrument is missing or does not answer](problems.md#instruments-instruments).

## The current limit {#limit}

Every run sends each source-meter channel its **Current limit (compliance)**{.ui} before the first voltage, so the
instrument itself keeps the current under that value whatever the experiment does ([The instruments](instruments.md#current-limit)).
The limit is set per channel on the instruments, with the other [safety limits](instruments.md#limits), and **is 1 µA until you
change it**. That is safe for a gate and too small for a channel that carries a current: a drain at tens of microamperes
reads a flat 1 µA, not a wrong number, and the cure is a higher limit. Choose it a little above the largest current you
expect, not the largest the instrument can give.

The driver also checks the value against the model's table below and refuses one outside it, before anything is sent. The
limit and the voltage also depend on each other: a 2400 gives 1.05 A up to 21 V but only 105 mA up to 210 V, so a
limit of 0.5 A with a level of 100 V is refused with a message that says to lower the current limit first.

## What each model allows {#models}

These are the figures the driver enforces, from the instruments' datasheets. A level or a limit outside them is
refused, and nothing is sent.

| Model | Voltage and current it can give | Current limit it accepts |
|---|---|---|
| 2400 | up to ±21 V at ±1.05 A; up to ±210 V at ±105 mA | 1 nA to 1.05 A |
| 2420 | up to ±21 V at ±3.15 A; up to ±63 V at ±1.05 A | 10 nA to 3.15 A |
| 6430 | up to ±210 V at ±105 mA | 1 fA to 105 mA |
| 2612, 2612A, 2612B (each channel) | up to ±20.2 V at ±1.5 A; up to ±202 V at ±100 mA | 10 nA to 1.5 A |

!!! warning "The 6430 row is not confirmed"
    The 6430's datasheet could not be fetched when the driver was written, so its figures are still to be checked
    against the manual. The lab's [lab check](#lab-check) confirms or corrects them.

The table caps the instrument, not the experiment. The instruments' **Maximum voltage**{.ui} is 200 V by default (the rule of
the old app for a back gate) and you can lower it, or raise it up to the model's range.

## Used as a meter {#meter}

A Keithley channel can also be used only to measure, in an experiment that offers it as a meter (the
[lock-in measurement](lockin.md#wires) does, as **Keithley meters**). Its **Meter mode** is one of three:

- **Voltmeter (sources 0 A)**: the channel sources 0 A under a **Voltage limit** (10 V at first) and reads the voltage. The
  limit has to be one the model allows; the output must be off when the run starts, or the run is refused ("Switch the output
  off before using it as a voltmeter").
- **Ammeter (sources 0 V)**: the channel sources 0 V under its current limit and reads the current. On an output that is
  already on at a voltage, it first walks to 0 V in the channel's steps; one sourcing current is refused.
- **Read it as it is**: nothing is changed and both voltage and current are read. An output that is off is refused ("The output is
  off: use it as a voltmeter or an ammeter").

When the run ends the channel is put back as found: an output the run switched on goes to 0 V and off; one that was on goes to
0 V and stays on. In one run a channel is a source or a meter, not both. Nothing is reset, as ever.

## The safety rules {#safety}

The driver keeps the rules of the lab's old app, and keeps them one step further:

- **It never resets the instrument.** A reset drops the output to 0 V in one jump and loses the voltage someone set on
  purpose; a jump through a gate can damage the device. Connecting and identifying only read. The first use of a
  channel in a run sets the source to voltage, the current reading to automatic range and the current limit, all
  explicitly, so a reset is not needed to reach a known state.
- **A current source that is off stays as you left it.** Zero, **Stop**{.ui} and a set to 0 V change nothing on it: nothing is
  out. It is set to voltage, with its current limit, only when a voltage other than 0 is asked of it.
- **The output stays on at 0 V after a run.** The run walks the voltage back to 0 V in steps, under the instruments' limits,
  and leaves the output switched on; a run never switches off an output that was on. A channel [kept on](instruments.md#kept) is kept
  at the voltage you chose.
- **A source set by hand to 0 A is switched off** by **Zero**{.ui}, by **All outputs to 0 V**{.ui} and by closing the
  instruments, on a channel a role uses.
- **A value the instrument cannot give is refused before it is sent.** A voltage beyond the model's range, a current limit
  outside its table, and a voltage that the current limit in force does not allow all end the run with a message that
  names the model and the limit.
- **A live output that sources current is refused.** If the channel is on and set to source current, not voltage, a run
  does not touch it: it ends with "channel out's output is on and sourcing current: nothing was changed". Switch the
  output off at the instrument, or use another channel.
- **The instrument's own errors are shown.** After configuring a channel the driver reads its error queue, and a setting
  the instrument refused ends the run with the instrument's own text.

The driver does not switch between the front and the rear terminals: they stay as the instrument has them.

## Stop a run if the output switches off {#output-check}

Each Keithley channel has a switch, **Stop a run if this output switches off**, on the instruments, off at first. On, the
driver asks the instrument on every reading whether the output is still on. If it is not, the run stops with "The gate's output
was switched off during the run" (the role's name, here the gate), and every channel is walked to 0 V as on any error. The question adds a few milliseconds
to each reading, so leave the switch off unless a run must not go on with a dead output. The switch is read at the start of
a run; it is greyed out while a run uses the instruments.

## The largest direct edge {#edge}

A Keithley channel sends a level in one command only if you set its **Largest direct edge** on the instruments
([Set the safety limits](instruments.md#limits)) and the change is not larger than it. The driver also checks the level
against the model's table and the current limit, as for every level. With no edge set, a run that asks for a direct edge is
refused before it starts ([Pulses](pulses.md#edges)).

## What the lab check will confirm {#lab-check}

The tests of the plugin run on a scripted instrument, never on a real one. What they cannot show is checked in the lab, on
the installed app, with a real Keithley:

- the search finds each Keithley, and a 2400 in 488.1 mode is reported;
- connecting a Keithley whose output is on leaves its level unchanged (the front panel shows it);
- a transfer curve and an output curve on a known device, with the settings of an old run, match it side by side in
  [Compare](analyse.md), including the sweep back and a device held by the 1 µA limit;
- both curves analyse in the app;
- the figures in the table above are confirmed or corrected.
