# Experiments

An experiment is a kind of measurement, for example a transfer curve. It comes in a plugin and has a form of values and a plot.
NanoApp ships the transfer curve and the IV curve, and a simulated source meter; to add, update or hide plugins, see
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
  gave channels on the [bench](bench.md#roles);
- whether it can start: green **Ready**{.ui}, or amber with the reason and a link to fix it;
- the tag **Last opened**{.ui} on the experiment you ran last in this project. The list opens with that card selected, or with
  the first one when the project has no run yet.

Click a card, or move with <kbd>↑</kbd> <kbd>↓</kbd> and press <kbd>↵</kbd>. The big button at the top says what <kbd>↵</kbd>
does: **Open**{.ui} or **Prepare**{.ui}, with the experiment's name. A card that cannot start still opens; its page says why.
**Go to the bench**{.ui} (or <kbd>1</kbd>) takes you to the bench.

??? note "Details: why a card cannot start"
    | The card says | What to do |
    |---|---|
    | **Needs gate: no channel chosen** | Choose a channel for the role on the bench. |
    | **smu1 is not connected** | Connect the instrument on the bench. |
    | **gate has no limits** or **has incomplete limits** | Set the three safety limits, or accept working without limits. |
    | **gate is at 2.000 V: bring outputs to zero first** | Press **All outputs to 0 V**{.ui}. |
    | **Sources 1 kept on at 0.500 V: zero it on the bench** | An earlier run left that channel on. Press **Zero**{.ui} on the bench (see [A channel kept on](bench.md#kept)). |
    | **A run is going: Transfer curve** | Wait, or press **Go to the run**{.ui}. |
    | **NOT safe: smu1 may still be live** | Look at the instrument and bring it to zero on the bench. |
    | **Plugin not prepared yet (first time only)** | Press **Prepare**{.ui}; see [below](#prepare). |
    | **The bench is busy** | Check again in a moment. |

### Filter the list {#filter}

With many experiments, type in **Filter experiments**{.ui} or press <kbd>F3</kbd>. It matches the words of the experiment's name
and plugin (for a damaged plugin, its file name), and the subtitle becomes "1 of 2 experiments". <kbd>Esc</kbd> clears the filter,
and a second <kbd>Esc</kbd> goes back to the list. When nothing matches, **Clear the filter**{.ui} shows every card again.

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
- **Plugins are looked for in**{.ui}, under the cards, lists the folders NanoApp searches that exist: the `plugins` folder of
  NanoApp itself first, then the one in your settings folder. Each is a link that shows it in the file manager.

## Fill the form {#form}

The page of an experiment has a form: one field per parameter in the card **Parameters**{.ui}, with its unit beside the value
and sometimes a line of help. Most parameters are numbers; a few are a choice from a list, or a switch.

The fields start with the values of your last run of this experiment in the project (the sample from the project's newest run),
or the experiment's own defaults when there is none. **Defaults**{.ui} puts the experiment's own values back.

![The form of an experiment, before the run](../assets/pictures/run-form.png)

A wrong value is explained under its field, and **Start**{.ui} stays off with a line naming the field.

??? note "Details: what the form says about a field"
    | It says | It means |
    |---|---|
    | **enter a value** | The field is empty. |
    | **not a number** | The text is not a number. |
    | **a whole number** | The parameter must be an integer, like 21. |
    | **at least 0.001 V** | Below the lowest value the experiment accepts. |
    | **at most 100 V** | Above the highest it accepts. |
    | **choose one of the list** | A list parameter has no valid choice. |

Below **Parameters**{.ui}, **More than one run?**{.ui} holds **Add to queue**{.ui} and **Add a series…**{.ui}: see
[the queue](run.md#queue).

### Choose the channels {#roles-card}

An experiment that works with instruments of several kinds, such as the lock-in sweep, has a card **Channels**{.ui} above
**Parameters**{.ui}, with one block per role. A role offers the channels you gave it on the [bench](bench.md#roles), with their
limits; here you pick which ones this run uses. A channel never serves two roles, so one taken by another role is not offered.

![The form of the lock-in sweep: the Channels card above the parameters](../assets/pictures/run-lockin-form.png)

A role has one of three shapes:

- **One channel**: a box with the channel, for example `lockin1 · ref`.
- **One channel, or none**: the same box with **None**{.ui} first. Choosing it runs without that instrument, and the experiment
  leaves its columns out.
- **A list**: a heading with the count it takes, for example **Sources (0 to 6)**, and a block per channel. The dashed
  **Add a DC source** adds the next free channel, **×** takes a block off, <kbd>Alt ↑</kbd> <kbd>Alt ↓</kbd> move it and
  <kbd>Del</kbd> removes it. **No free channel.**{.ui} appears when all channels of that kind are in use.

A block can carry **settings of its own** under its channel. In the picture each source has **Use** (**fixed**, **inner** or
**outer**) and the fields that go with it: a **Value** for a fixed source, **Start**{.ui}, **Stop**{.ui} and **Points**{.ui} for
an axis (see [fields that appear when needed](#when)). Each block has its own values. The queue, a series and the run's record
keep them like any other value.

When the experiment lets you choose what happens to a channel at the end, the block has **At the end**{.ui}:

- **Zero**{.ui} brings the channel to 0 V when the run ends;
- **Keep on**{.ui} leaves it at its voltage with the output on. The result line says so ("gate kept on at 1.200 V") and the bench
  shows the channel as [kept on](bench.md#kept).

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
stays within what the lock-in can do. A problem appears in red under the field it concerns and keeps **Start**{.ui} off. The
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

Next: [make a run](run.md).
