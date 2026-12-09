# Experiments

An experiment is a kind of measurement, for example a transfer curve. Experiments come in plugins; NanoApp lists the ones it
finds. Each one has a form of values and a plot.

NanoApp comes with two experiments, the transfer curve and the IV curve, and with an instrument model, the simulated source
meter. They are plugins in the `plugins` folder of NanoApp itself, the first entry under **Plugins are looked for in**{.ui} at the
bottom of the Experiments screen. Plugins you add go in the `plugins` folder of your settings folder, the second entry. NanoApp
lists only the folders that exist. To add, update or hide plugins without handling a folder yourself, use **Settings**{.ui}, **Plugins**{.ui}
(see [Plugins in Settings](plugins.md)).

## Choose an experiment {#choose}

Press **Experiments**{.ui} in the side bar, or press <kbd>2</kbd>. The screen lists one card for each experiment. The
subtitle counts them, for example "1 experiment found".

![The list of experiments](../assets/pictures/experiments.png)

A card shows:

- the experiment's name, and the plugin it comes from, with its version;
- **Needs**: the roles it uses and their kind, for example "Needs gate and drain (source meters)". These are the roles you
  gave channels on the [bench](bench.md#roles);
- one line that says if it can start, with a dot: green **Ready**{.ui}, or amber with the reason it cannot, and a link that
  takes you to fix it;
- tag **Last opened**{.ui} on the experiment you ran last in this project. The list opens with that card selected, or with the first
  card when the project has no run yet (cards follow the order of the plugins' names). It may not be the one you want: click the
  card, or move with <kbd>↑</kbd> <kbd>↓</kbd>.

The reasons you can meet, and what to do:

| The card says | What to do |
|---|---|
| **Needs gate: no channel chosen** | Choose a channel for the role on the bench. |
| **smu1 is not connected** | Connect the instrument on the bench. |
| **gate has no limits** or **has incomplete limits** | Set the three safety limits, or accept working without limits. |
| **gate is at 2.000 V: bring outputs to zero first** | Press **All outputs to 0 V**{.ui}. |
| **Sources 1 kept on at 0.500 V: zero it on the bench** | An earlier run left that channel on. Press **Zero**{.ui} on the bench (see [A channel that is kept on](bench.md#kept)). |
| **A run is going: Transfer curve** | Wait for it, or go to it with **Go to the run**{.ui}. |
| **NOT safe: smu1 may still be live** | Look at the instrument and bring it to zero on the bench. |
| **Plugin not prepared yet (first time only)** | Press **Prepare**{.ui}; see below. |
| **The bench is busy** | Wait a moment and look again. |

The link on the card, **Go to the bench**{.ui}, takes you to the bench (you can also press <kbd>1</kbd>). A card that cannot
start can still be opened; its page says why.

Open an experiment by clicking its card, or by moving to it with <kbd>↑</kbd> <kbd>↓</kbd> and pressing <kbd>↵</kbd>. The big
button at the top says what <kbd>↵</kbd> does: it reads **Open**{.ui} and the experiment's name, or **Prepare**{.ui} and its name.

### The first time: prepare a plugin {#prepare}

Each plugin runs in an environment of its own. The first time you open an experiment, NanoApp must build it. The card says
**Plugin not prepared yet (first time only)**, and the button says **Prepare**{.ui}. Press it. While it works, the card says
**Preparing plugin (first time only)** with the time passed, and a **Cancel**{.ui} link. This needs the program `uv`
installed on the computer; if you do not have it, [install uv](https://docs.astral.sh/uv/getting-started/installation/) first. When it is done the card says **Ready**{.ui}. You will not have to wait again.

### When there is nothing, or something is broken {#empty}

- **No experiments installed yet**{.ui}: NanoApp found no plugin. The screen says in which folder to put them. **Open folder**{.ui}
  shows it in the file manager and **Refresh**{.ui} looks again.
- A card tagged **Cannot be opened**{.ui}: its plugin is damaged. The card says **Not listed as an experiment**. Press
  **Details**{.ui} (or <kbd>D</kbd>) to read what is wrong, and show it to whoever wrote the plugin.
- The line **Plugins are looked for in**{.ui} under the cards lists the folders NanoApp searches. Each is a link that shows the
  folder in the file manager.

## Fill the form {#form}

An experiment's page has a form: one field for each parameter, in a card called **Parameters**{.ui}. Each field shows its
unit beside the value, and may have a line of help under it. The fields start with the experiment's own default values.
**Defaults**{.ui} puts them back.

![The form of an experiment, before the run](../assets/pictures/run-form.png)

Most parameters are numbers. A few are a choice from a list, or a switch. If a value is wrong, the form says why under the field:

| It says | It means |
|---|---|
| **enter a value** | The field is empty. |
| **not a number** | You typed something that is not a number. |
| **a whole number** | The parameter must be a whole number, like 21. |
| **at least 0.001 V** | The value is below the lowest the experiment accepts. |
| **at most 100 V** | The value is above the highest it accepts. |

While any field is wrong, **Start**{.ui} is off and a line under it says which field is not valid.

### The Channels card {#roles-card}

An experiment that works with instruments of several kinds, such as the lock-in sweep, has a second card above
**Parameters**{.ui}: **Channels**{.ui}. It holds one block for each role of the experiment. The channels it offers are the ones you
gave the role on the [bench](bench.md#roles), with their limits; here you choose which of them this run uses.

![The form of the lock-in sweep: the Channels card above the parameters](../assets/pictures/run-lockin-form.png)

A role comes in three shapes:

- **One channel.** A box with the channel, for example `lockin1 · ref`. It is always there.
- **One channel, or none.** The same box, with **None**{.ui} first in its list. Choose **None**{.ui} to run without that
  instrument; the experiment then leaves its columns out.
- **A list.** A heading with the count it takes, for example **Sources (0 to 6)**, and one block for each channel you
  picked. Press the dashed **Add a DC source** to add the next free channel, and the **×** on a block to take it off. Press
  <kbd>Alt ↑</kbd> or <kbd>Alt ↓</kbd> on a block to move it, <kbd>Del</kbd> to remove it. When every channel of that kind is
  used, a line under it says **No free channel.**{.ui}. One channel never serves two roles, so a channel taken by another role is not offered.

A block can carry **settings of its own**, in a row under its channel. In the picture, each source has **Use**
(**fixed**, **inner** or **outer**), and then the fields that go with it: a **Value** for a fixed source, **Start**{.ui},
**Stop**{.ui} and **Points**{.ui} for an axis (see [Fields that appear when needed](#when)). Each block has its own values, so
two sources can do different things. The queue, a series and the run's record keep them like any other value.

When the experiment lets you choose what happens to a channel at the end, the block has **At the end**{.ui} with
**Zero**{.ui} and **Keep on**{.ui}. **Zero**{.ui} brings the channel back to 0 V when the run ends, as always. **Keep on**{.ui} leaves it at
its voltage with the output on; the result line says so ("gate kept on at 1.200 V") and the bench shows the channel as
[kept on](bench.md#kept). When a channel can only be kept on, such as the reference of a lock-in, there is no choice to make.
Under a channel that is kept on now, the block says "kept on at 0.500 V".

![A finished run that kept its gate on](../assets/pictures/run-done-kept.png)

### Groups {#groups}

A long form is split into groups, each with a heading: in the picture, **Reference** and **Timing**. A group that
starts folded shows only its heading and **Show more**{.ui}; press it to open the fields, and
**Show less**{.ui} folds them again. Use it for settings you rarely touch. NanoApp remembers how you left each group while the
program runs. A folded group opens by itself when one of its fields is wrong, so you never miss the reason **Start**{.ui} is off.

### Fields that appear when needed {#when}

Some fields matter only for some values of another field. They appear when they matter and are gone when they do not: a
**Value** for a source that is fixed, **Start**{.ui}, **Stop**{.ui} and **Points**{.ui} for one that sweeps. Change **Use** and the
fields change. A field you cannot see is not checked, is not saved with the run and is not offered to a [series](run.md#series).

### A file {#file}

A parameter can be a file, for example a list of gate values. The field has **Choose…**{.ui}, and after you choose, the file's name
and its size. NanoApp reads the file at that moment, so the experiment can check what is in it; the form says if it cannot read it or
if it is too big, or of the wrong kind.

If the file changes on disk after you chose it, the field says "changed on disk" and offers **Read again**{.ui}. Nothing changes until you
press it: the run uses exactly what the form checked. When the run starts, NanoApp keeps a copy of the file in the run's folder, so
you can always see what the run used.

![A form with a file, and the summary that asks you to confirm](../assets/pictures/run-confirm-form.png)

### What the run will write {#writes}

Under the form a line starting "Writes:" lists the columns of the run's table, for example "Writes: gate, X, Y". It follows
the form: leave an optional instrument out, or turn a source into an axis, and the columns change. It is what you will find in
the CSV and in the plots.

### The experiment's own problems {#own-problems}

Besides the limits of each field, an experiment can check the form as a whole: for example that the harmonic times the
frequency stays below what the lock-in can do. A problem it finds appears under the field it concerns, in red, like the others
(see the table above), and **Start**{.ui} stays off until it is gone. The check runs in the experiment's own program while you
type, so the message may come a moment after you stop.

### Before this run {#before-run}

Some experiments ask you to look once more before they start. Press **Start**{.ui} (or <kbd>Ctrl ↵</kbd>) and a dialog, **Before this run**{.ui},
lists what is about to happen: the sample, how many points, how long it will take, that the outputs will be on.

- <kbd>Ctrl ↵</kbd> or **Start**{.ui} starts the run. <kbd>↵</kbd> alone does not: the focus begins on **Cancel**{.ui}, so a quick
  tap on <kbd>↵</kbd> cannot start a measurement.
- **Cancel**{.ui} or <kbd>Esc</kbd> closes the dialog and starts nothing.
- The summary is made by the experiment while you wait; if it takes a moment, the dialog says so.

When you add the run to the queue instead, or [a series](run.md#series), the summary is kept with each entry and the queue does not stop
to ask. See [The queue](run.md#queue).

If the experiment has no summary, **Start**{.ui} starts at once, as it always did.

Under the form, **Details (optional)**{.ui} lets you name the run; see [A run](run.md#details).

Next: [make a run](run.md).
