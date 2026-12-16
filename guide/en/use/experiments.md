# Experiments

An experiment is a kind of measurement, for example a transfer curve. It comes in a plugin and has a form to fill in and a plot.
NanoApp ships the transfer curve and the output curve, and a simulated source meter; to add, update or hide plugins, see
[Plugins in Settings](plugins.md).

!!! abstract "At a glance"
    The Experiments screen has one card per experiment, and each card says whether it can start. Open one to fill in its form.
    The form starts from your last run of that experiment. **Start**{.ui} stays off while a field is wrong.

## Choose an experiment {#choose}

Press **Experiments**{.ui} in the side bar, or <kbd>2</kbd>. The subtitle counts the cards ("1 experiment found") and, when a
plugin is damaged, how many cannot be read.

![The list of experiments](../assets/pictures/experiments.png)

A card shows:

- the experiment's name, and its plugin with the version;
- **Needs**: the roles it uses, grouped by kind, for example "Needs a gate and a drain (Source meter)". They are the roles you
  gave channels on the [instruments](instruments.md#roles);
- whether it can start: green **Ready**{.ui}, or the first reason it cannot, in amber (in red for **NOT safe**{.ui} and for a plugin
  that cannot be read, **Not listed as an experiment**{.ui}), with a button to put it right: **Go to the instruments**{.ui}, **Go to the run**{.ui} or **Prepare**{.ui}.
  While the plugin is being prepared the card shows the time passed and **Cancel**{.ui};
- the tag **Last run**{.ui} on the experiment you ran last in this project. The list opens with that card selected, or with
  the first one when the project has no run yet.

Click a card, or move with <kbd>↑</kbd> <kbd>↓</kbd> and press <kbd>↵</kbd>. The big button at the top says what <kbd>↵</kbd>
does: **Open**{.ui} or **Prepare**{.ui}, with the experiment's name. A card that cannot start still opens; its page says why.
**Go to the instruments**{.ui} (or <kbd>1</kbd>) takes you to the instruments.

??? note "Details: why a card cannot start"
    The card names the first reason only; the page of the experiment says the same under **Start**{.ui}.

    | Message | What happened | What to do |
    |---|---|---|
    | **gate needs a channel** | No channel has been given to the role. | **Go to the instruments**{.ui} and choose a channel for the role. |
    | **gate needs this kind of instrument: Source meter (not Lock-in)** | The channel of the role belongs to another kind of instrument than the experiment asks for. If both kinds are the same, the instrument's driver lacks a function the experiment uses. | Choose on the instruments a channel of the right kind, or another instrument. |
    | **smu1 is not connected** | The instrument of the role is not connected. | Connect it on the instruments. |
    | **gate has no limits** or **gate has incomplete limits** | The channel of the role has no safety limits, or not all three. | Set the three limits on the instruments, or accept working without limits. |
    | **gate is at 2.000 V: bring outputs to zero first** | The channel is not at zero, and it is not a kept channel that the run would take over. | **Go to the instruments**{.ui} and bring the channel to zero. On the experiment's page, under **Start**{.ui}, **All outputs to 0 V**{.ui} does it for every channel. |
    | **Sources 1 kept on at 0.500 V: zero it on the instruments** | An earlier run left that channel on, and this experiment does not use it. A channel the experiment uses is taken over: the run starts from the value it has. | Press **Zero**{.ui} on the channel's row on the instruments (see [A channel kept on](instruments.md#kept)), or use that channel in the run. |
    | **A run is going: Transfer curve** | The instruments are lent to another run. | Wait, or press **Go to the run**{.ui}. |
    | **NOT safe: smu1 may still be live** | An output could not be confirmed at zero. The card is red. | Look at the instrument and bring it to zero from the instruments (see [When something goes wrong](problems.md#not-at-zero)). |
    | **Plugin not prepared yet (first time only)** | The plugin's environment has not been built yet. | Press **Prepare**{.ui}; see [below](#prepare). |
    | **The instruments are busy** | The instruments are moving outputs: **All outputs to 0 V**{.ui} is running, a channel is being stepped to its value, or a ramp is paused. | Wait until it has finished, or resume the paused one on the instruments; **Go to the instruments**{.ui} shows it. |
    | **Cannot start** | The channels given to the roles do not fit what the experiment needs, for example too few or too many for a list. | Check the channels of its roles on the instruments. |

    Under **Start**{.ui} three more reasons can appear: **This experiment is not there any more** (its plugin was moved or removed
    since the list was read: put it back and open the list again), **The project is closing** (nothing to do; the project is being
    left) and **… is being changed in Settings; try again when it is done** (the experiment's plugin is being changed there: wait).

### Filter the list {#filter}

With many experiments, type in **Filter experiments**{.ui} or press <kbd>F3</kbd>. Each word typed must be the start of a word of the experiment's
name, of its plugin or (for a damaged plugin) of its file name, so "trans" finds "Transfer curve". The subtitle becomes "1 of 2
experiments". The first <kbd>Esc</kbd> clears the filter and puts the focus on the list; a further <kbd>Esc</kbd> goes to the
**Overview**{.ui}. When nothing matches, **Clear the filter**{.ui} shows every card again.

### Prepare a plugin the first time {#prepare}

Each plugin runs in an environment of its own, built once. The card says **Plugin not prepared yet (first time only)**; press
**Prepare**{.ui}. The card shows **Preparing plugin (first time only)** with the time passed and a **Cancel**{.ui} link, then
**Ready**{.ui}. The build needs the program `uv` ([install it](https://docs.astral.sh/uv/getting-started/installation/) if the
computer has none).

### When there is nothing, or something is broken {#empty}

- **No experiments installed yet**{.ui}: NanoApp found no plugin. The screen names the folder to put them in; **Open folder**{.ui}
  shows it in the file manager and **Refresh**{.ui} looks again.
- **Cannot be opened**{.ui} on a card: its plugin is damaged (the card says **Not listed as an experiment**). **Details**{.ui}
  (or <kbd>D</kbd>) shows what is wrong, to pass on to the plugin's author.
- **Plugins are looked for in**{.ui}, under the cards, lists the folders NanoApp searches, the ones that exist: the `plugins` folder of
  NanoApp itself (the one shipped with an installed app), then the one in your settings folder, then each folder added as a
  plugin source (see [Plugins in Settings](plugins.md)), including those of hidden plugins. Each is a link that shows it in the file manager.

## Fill the form {#form}

The page of an experiment has a form: one field per parameter in the card **Parameters**{.ui}. Parameters are the experiment's
settings for one run (sweep range, step, wait…); each field has its unit beside the value and sometimes a line of help. Most
parameters are numbers; a few are a choice from a list, or a switch.

The fields start with the parameters of your last run of this experiment in the project (the sample from the project's newest
run), or the experiment's own defaults when there is none. **Defaults**{.ui} sets every parameter to the experiment's default and
forgets the files chosen (a file parameter has no default: choose it again with **Choose…**{.ui}). The channels, **Name**{.ui},
**Sample**{.ui} and **Notes**{.ui} stay as they are.

![The form of an experiment, before the run](../assets/pictures/run-form.png)

A wrong value is explained under its field, and **Start**{.ui} stays off with a line naming the field.

??? note "Details: what the form says about a field"
    | Message | What happened | What to do |
    |---|---|---|
    | **enter a value** | The field is empty. | Type a value. |
    | **not a number** | The text is not a number. | Type a number; the unit is not part of the text. |
    | **a whole number** | The parameter must be an integer, like 21. | Type a whole number. |
    | **at least 0.001 V** / **at most 100 V** | The value is below the lowest or above the highest the experiment accepts; the message shows the bound with its unit. | Type a value within the bound. |
    | **choose one of the list** | A list parameter holds no valid choice. | Choose one from the list. |
    | **not a parameter of this experiment** | The form holds a parameter that this experiment does not have. | Press **Defaults**{.ui}, or open the experiment again. |
    | **not a valid value** | The experiment's own check refuses this field. Under a parameter the author's reason is not shown. | Change the value and the fields it depends on; see [the experiment's own checks](#own-problems). |
    | **choose a file** | A file parameter has no file yet. | Press **Choose…**{.ui}. |
    | **must be a .csv file**, **larger than 64 kB**, **cannot be read: …**, **not a file on this computer**, **the file name cannot be used** | The file has the wrong ending, is too big, could not be opened (the system's reason follows), is not a local file, or its name is reserved or has forbidden characters. | Choose another file, or fix the one named. |
    | **changed on disk: read it again** | The file changed after it was read. | Press **Read again**{.ui}. |
    | **choose a channel**, **this channel is already used** | A role has no channel, or the same channel is chosen twice. | Choose a different channel for it. |
    | **pick at least 2** / **pick at most 4** | A list role holds fewer or more channels than the experiment accepts. | Add or remove blocks. |
    | **smu1 · ch1 is not on the instruments**, **this channel cannot end that way** | A channel chosen earlier is no longer on the instruments; or the experiment does not allow the At end choice made. | Choose the channel again, or another At end choice. |

    The line under **Start**{.ui} names the first wrong field ("Vds is not valid"); the reason is under the field itself.

Below **Parameters**{.ui}, **More than one run?**{.ui} holds **Add to queue**{.ui} and **Add a series…**{.ui}: see
[the queue](run.md#queue).

### Choose the channels {#roles-card}

An experiment that works with instruments of several kinds, such as the lock-in sweep, has a card **Channels**{.ui} above
**Parameters**{.ui}, with one block per role. A role offers the channels you gave it on the [instruments](instruments.md#roles), with their
limits; here you pick which ones this run uses. A channel never serves two roles, so one taken by another role is not offered.

![The form of the lock-in sweep: the Channels card above the parameters](../assets/pictures/run-lockin-form.png)

A role has one of three shapes:

- **One channel**: a box with the channel, for example `lockin1 · ref`.
- **One channel, or none**: the same box with **None**{.ui} first. Choosing it runs without that instrument, and the experiment
  leaves its columns out.
- **A list**: a heading with the count it takes, for example **Sources (0 to 6)**, and a block per channel. The dashed
  **Add a DC source** adds the next free channel, **×** takes a block off, <kbd>Alt ↑</kbd> <kbd>Alt ↓</kbd> move it and
  <kbd>Del</kbd> removes it. **No free channel.**{.ui} appears when all channels of that kind are in use.

A block can carry **fields of its own** under its channel. In the picture each source has **Use** (**fixed**, **inner** or
**outer**) and the fields that go with it: a **Value** for a fixed source, **Start**{.ui}, **Stop**{.ui} and **Points**{.ui} for
an axis (see [fields that appear when needed](#when)). Each block has its own. The queue and the run's record
keep them like the parameters; a series can vary only a parameter.

When the experiment lets you choose what happens to a channel at the end, the block has **At the end**{.ui}:

- **Zero**{.ui} brings the channel to 0 V when the run ends;
- **Keep on**{.ui} leaves it at its voltage with the output on, after **Done**{.ui} and after **Stopped**{.ui}. After **Failed**{.ui}
  NanoApp tries to bring it to zero like every other channel. The result line says so ("gate kept on at 1.200 V") and the instruments show the channel as [kept on](instruments.md#kept).

Every other channel is brought to zero at the end of the run.

Where a channel can only be kept on, such as the reference of a lock-in, there is nothing to choose. A channel kept on now shows "kept on
at 0.500 V" in its block.

![A finished run that kept its gate on](../assets/pictures/run-done-kept.png)

### Fold the rarely used fields {#groups}

A long form is split into groups with a heading (in the picture, **Reference** and **Timing**). A group that starts folded shows
its heading and **Show more**{.ui}; **Show less**{.ui} folds it again. NanoApp remembers each group until the program closes.
A folded group opens by itself when one of its fields is wrong.

### Fields that appear when needed {#when}

Some fields matter only for certain values of another: a **Value** for a fixed source, **Start**{.ui}, **Stop**{.ui} and
**Points**{.ui} for one that sweeps. Change **Use** and the fields change. A hidden field is not checked, not saved with the run
and not offered to a [series](run.md#series).

### Use a file as a parameter {#file}

A parameter can be a file, for example a list of gate values. **Choose…**{.ui} reads it at once, so the experiment can check its
content; the field then shows the name and size. The form says if the file cannot be read, is too big, or is of the wrong kind.

If the file changes on disk afterwards, the field says "changed on disk" and offers **Read again**{.ui}. Nothing changes until
it is pressed: the run uses exactly what the form checked. At start NanoApp copies the file into the run's folder.

![A form with a file, and the summary that asks you to confirm](../assets/pictures/run-confirm-form.png)

### See what the run will write {#writes}

Under the form, "Writes:" lists the columns of the run's table, for example "Writes: gate, X, Y". It follows the form: leave out
an optional instrument or turn a source into an axis and the columns change. They are the columns of the CSV and the plots.

### The experiment's own checks {#own-problems}

Besides each field's limits, an experiment can check the form as a whole, for example that the harmonic times the frequency
stays within what the lock-in can do. A problem keeps **Start**{.ui} off. Under a channel it appears in red with the experiment's own reason. Under a parameter the field
only says "not a valid value": the author's reason is not shown there. The
check runs in the experiment's own program while you type, so the message may lag a moment.

### Confirm before the run {#before-run}

Some experiments show a summary first. **Start**{.ui} (or <kbd>Ctrl ↵</kbd>) then opens **Before this run**{.ui}, listing what
is about to happen: the sample, the number of points, the duration, that outputs will be on. The experiment makes the summary
while you wait.

- <kbd>Ctrl ↵</kbd> or **Start**{.ui} starts the run. <kbd>↵</kbd> alone does not: the focus begins on **Cancel**{.ui}.
- **Cancel**{.ui} or <kbd>Esc</kbd> closes the dialog and starts nothing.

An experiment without a summary starts at once. The queue keeps the summary with each entry and asks for it again before the
entry starts; see [when the queue waits](run.md#hold).

**Details (optional)**{.ui} under the form names the run; see [A run](run.md#details).

## The experiments that ship with NanoApp {#shipped}

NanoApp brings the [transfer curve and the output curve](instruments.md#roles), the FET analyses ([Analyse a run](analyse.md)) and three more things, described here: a
map of the drain current, an experiment that waits for a temperature, and a cryostat that is simulated.

### Gate–drain map {#map}

**Gate–drain map** measures the drain current over a grid: the gate takes each value from **Gate from** to **Gate to**, and at each
gate value the drain is swept from **Drain from** to **Drain to**. It takes the roles `gate` and `drain`, both source meters.

| Field | Meaning |
|---|---|
| **Gate from**, **Gate to**, **Gate step** | The gate values, one line of the map each. |
| **Drain from**, **Drain to**, **Drain step** | The drain values on each line. |
| **Lines** | **Raster**: the drain is swept the same way on every line, and walked back to its start between lines, at the speed of its limits (never in one jump). **Serpentine**: the drain is swept forwards and then backwards, line after line, and is never walked back. |
| **Settling time** | The wait after each point is set, before it is read. |
| **Settling time per line** | The wait after the gate has moved, before the line starts. |

A map is capped at **4 000 000 points** (gate values times drain values). A form with more shows under **Drain step** how many it would be:
"The map would have 4040000 points (2020 lines of 2000); at most 4000000", and **Start**{.ui} stays off. Under that, **Start**{.ui} opens
**Before this run**{.ui} ([Confirm before the run](#before-run)) with the number of points and lines and "Estimated time", from the settling times.

![The map filling in while the run goes](../assets/pictures/run-map.png)

The plot is two maps, the drain current and the gate current, with a symmetric colour scale (the current changes sign across zero drain
bias), and the drain current against the drain voltage, one curve per gate value (see [A family of curves](run.md#families)). The map
fills point by point as they arrive, even at 2000 × 2000 cells, and the window stays usable; the curves show the latest 20 lines while the
run goes, and all of them when it ends. In the record and in Compare, the family follows the usual rule.

**Stop**{.ui} works at every point, not only between lines: the run ends within one point, and each channel then goes where its **At end**
says, **Zero**{.ui} or **Keep on**{.ui} (see [A channel kept on](instruments.md#kept)).

### Set temperature {#set-temperature}

**Set temperature** sets a temperature controller and waits until the temperature has settled. It takes one role, `controller`, a channel of
the kind **Temperature controller**, and runs the way any experiment does: it can be queued, and a [series](run.md#series) can step it.

| Field | Meaning |
|---|---|
| **Target** | The temperature to reach, in K (300 by default). |
| **Tolerance** | How far from the target still counts as there, in K (0.1). |
| **Dwell** | How long the temperature must stay within the tolerance, in s (60). If it leaves, the count starts again. |
| **Timeout** | How long to wait in all, in s (1800, which is 30 minutes). |

The plot shows the temperature against time, read once a second. The run ends when the temperature has stayed within the tolerance for the
dwell. If it has not by the timeout, the run fails with a sentence that says how far it got: "79.2 K, not within 0.1 K of 80 K after 30 min".
A queue holds on a failed run (see [when the queue waits](run.md#hold)).

The controller is kept on at the end, at the target, whether the run ends well or not: the temperature stays for the runs that
follow. It leaves that value only when another run sets it or when you zero it on the instruments (see [A channel kept on](instruments.md#kept)).

### The simulated cryostat {#cryostat}

Like the simulated source meter, the **Simulated cryostat** lets you try **Set temperature** with no hardware, and appears with **Simulated instruments**{.ui}
**On**{.ui} (see [Try it with simulated instruments](instruments.md#simulated)). Its one channel, `sample`, starts at 300 K and follows the set point with a lag,
and some noise: `CRYO::5` lags by 5 s and `CRYO::1` by 1 s. Its limits are those of any temperature controller: **Max temperature**, in K, which
no set point may pass, and **Max rate**, in K/min, at which the set point is walked towards a far target.

Next: [make a run](run.md).
