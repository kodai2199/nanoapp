# Experiments

An experiment is a kind of measurement, for example a transfer curve. It comes in a plugin and has a page with connections to
make, a form to fill in and a plot. NanoApp ships the transfer curve and the output curve, and a simulated source meter; to add,
update or hide plugins, see [Plugins in Settings](plugins.md).

!!! abstract "At a glance"
    The Experiments screen is step 2: one card per experiment, and each card says whether it can start. An experiment's page
    reads top to bottom, in the order of the work: **1 Connections** (which channel plays each part, then **Confirm connections**),
    **2 Set up the run** (the parameters, and a preview of what the run will do) and **3 Live**. **Start**{.ui} stays off
    while a field is wrong or the connections are not confirmed.

## Choose an experiment {#choose}

Press **Experiments**{.ui} in the sidebar, or <kbd>2</kbd>. The subtitle counts the cards ("1 experiment found") and, when a
plugin is damaged, how many cannot be read.

![The list of experiments](../assets/pictures/experiments.png)

A card shows:

- the experiment's name, and the plugin and its version;
- **Needs**: the connections it uses, grouped by kind, for example "Needs gate and drain (Source meter)". They are the channels you
  pick on the page, [in Connections](#connections);
- whether it can start: green **Ready**{.ui}, or the first reason it cannot, in amber (in red **NOT safe**{.ui}, and for a plugin that
  cannot be read, **Not listed as an experiment**{.ui}), with a button to put it right: **Go to the instruments**{.ui}, **Go to the run**{.ui} or **Prepare**{.ui}.
  While the plugin is prepared the card shows the time passed and **Cancel**{.ui};
- the tag **Last run**{.ui} on the experiment you ran last in this project. The list opens with that card selected, or the
  first one when the project has no run yet.

Click a card, or move with <kbd>↑</kbd> <kbd>↓</kbd> and press <kbd>↵</kbd>. The big button at the top says what <kbd>↵</kbd>
does: **Open**{.ui} or **Prepare**{.ui}, with the experiment's name. A card that cannot start still opens; the page says why.
To go back to the instruments, use step 1 in the sidebar (or <kbd>1</kbd>).

??? note "Details: why a card cannot start"
    The card names the first reason only; the experiment's page says the same in **Connections**.

    | Message | What happened | What to do |
    |---|---|---|
    | **gate needs a channel** | No channel has been chosen for the connection. | Open the experiment and choose one in **Connections**. |
    | **gate needs the kind of instrument: Source meter (not Lock-in)** | The channel of the connection belongs to another kind of instrument than the experiment asks for. If both kinds are the same, the instrument's driver lacks a function the experiment uses. | Choose a channel of the right kind, or another instrument. |
    | **smu1 is not connected** | The instrument of the channel is not connected. | Connect it on the instruments. |
    | **gate has no limits** or **gate has incomplete limits** | The channel has no safety limits, or not all of them. | Set the limits on the instruments, or accept working without limits ([below](#connections)). |
    | **gate is at 2.000 V: bring outputs to zero first** | The channel is not at zero, and it is not a kept channel the run would take over. | **Go to the instruments**{.ui} and bring the channel to zero; **All outputs to 0 V**{.ui} does it for every channel. |
    | **Sources 1 kept on at 0.500 V: zero it on the instruments** | An earlier run left the channel on, and this experiment does not use it. A channel the experiment uses is taken over: the run starts from the value it has. | Press **Zero**{.ui} on the channel's row on the instruments (see [A channel kept on](instruments.md#kept)), or use that channel in the run. |
    | **A run is going: Transfer curve** | The instruments are lent to another run. | Wait, or press **Go to the run**{.ui}. |
    | **NOT safe: smu1 may still be live** | An output could not be confirmed at zero. The card is red. | Look at the instrument and bring it to zero from the instruments (see [When something goes wrong](problems.md#not-at-zero)). |
    | **Plugin not prepared yet (first time only)** | The plugin's environment has not been built yet. | Press **Prepare**{.ui}; see [below](#prepare). |
    | **The instruments are busy** | The instruments are moving outputs: **All outputs to 0 V**{.ui} is running, or a channel is being stepped to its value. | Wait until it has finished. |
    | **Cannot start** | The channels chosen do not fit what the experiment needs, for example too few or too many for a list. | Check the channels in **Connections**. |

    Under **Start**{.ui} three more reasons can appear: **This experiment is not there any more** (its plugin was moved or removed
    since the list was read: put it back and open the list again), **The project is closing** (nothing to do; the project is being
    left) and **… changed in Settings; try again when it is done** (the experiment's plugin is being changed there: wait).

### Filter and order the list {#filter}

With many experiments, type in **Filter experiments**{.ui} or press <kbd>F3</kbd>. Each word typed must start a word of the experiment's
name, its plugin or (for a damaged plugin) its file name, so "trans" finds "Transfer curve". The subtitle becomes "1 of 2
experiments". The first <kbd>Esc</kbd> clears the filter and puts focus on the list; a further <kbd>Esc</kbd> goes to the
**Overview**{.ui}. When nothing matches, **Clear the filter**{.ui} shows every card again.

**Order by**{.ui}, on the same line, sorts the cards. **Last used**{.ui}, the usual order, starts with the experiments run most
recently in this project; the others follow by name, and those that cannot be opened come last. **Name**{.ui} sorts all of them
alphabetically. The choice is kept for each user.

### Prepare a plugin the first time {#prepare}

Each plugin runs in an environment of its own, built once. The card says **Plugin not prepared yet (first time only)**; press
**Prepare**{.ui}. The card shows **Preparing plugin (first time only)**, the time passed and a **Cancel**{.ui} link, then
**Ready**{.ui}. The build needs the program `uv` ([install it](https://docs.astral.sh/uv/getting-started/installation/) if
the computer has none).

The same place shows live progress, in words: **Resolving packages…**{.ui}, **Fetching packages…**{.ui},
"Downloading numpy (12.3 MiB) · 3 of 7 done" for each package, **Downloading Python…**{.ui} when `uv` has to fetch Python itself,
**Installing packages…**{.ui} and **Finishing…**{.ui}. The same words appear on the experiment's page and in
[Settings › Plugins](plugins.md). Preparing never blocks the window: the rest of the app stays usable. A failure keeps the last lines
`uv` printed, and says in words whether the network was the cause (no connection, timed out).

### Nothing, or something broken {#empty}

- **No experiments installed yet**{.ui}: NanoApp found no plugin. The screen names the folder to put them in; **Open folder**{.ui}
  shows it in the file manager and **Refresh**{.ui} looks again. **New plugin…**{.ui} starts one of your own from an example.
- **Cannot be opened**{.ui} on a card: the plugin is damaged (the card says **Not listed as an experiment**). **Details**{.ui}
  (or <kbd>D</kbd>) shows what is wrong, to pass on to the plugin's author.
- **Plugins are looked for in**{.ui}, under the cards, lists the folders NanoApp searches, the ones that exist: the `plugins` folder
  of NanoApp itself (the one shipped with the installed app), then the one in the settings folder, then any folder added as a
  plugin source (see [Plugins in Settings](plugins.md)), including hidden plugins. Each link shows it in the file manager.

## The experiment's page {#page}

The page reads from top to bottom, in the order of the work, and the sections are there before there is anything in them:

1. **Connections**, in its own card;
2. **Set up the run**, in another card;
3. **Live**, the plot and its readings, empty until the run starts; then the **Log**, which has no number and comes last.

The title line holds the experiment's name and its state. Before a run the main button, **Start**{.ui}, is at the foot of
section 2. During a run **Pause**{.ui} and **Stop**{.ui} are in the title line. After a run it is **Start again**{.ui} and
**Open in Runs**{.ui}. While another experiment runs, this page's **Start**{.ui} reads **Add to runs queue**{.ui}.

![The experiment's page, before a run](../assets/pictures/run-form.png)

### 1 Connections {#connections}

An experiment works with instruments through **connections**: the names it gives to the channels it needs, such as `gate` and
`drain`. This card has **one line per connection** and nothing else. Choose which channel plays each part; nothing is saved until you confirm.
A line reads like this:

> gate **[ smu1 · a — back gate ]** 25 V · 1 µA · steps of 1 V every 0.3 s

The box offers the channels of the right kind, each by its **Wired to** word from the [instruments](instruments.md#wired-to) ("back gate"),
and the line ends with that channel's limits, written with SI prefixes. A channel serves one connection only, so one taken by another connection
is not offered. A channel is chosen for you only when the project saved it, when its word matches the connection's name, or when you
used it last for this experiment; otherwise the box stays empty and you pick. A free channel is never picked by itself.

A confirmation holds for the instrument it was made on. If that instrument is removed and another is added under the same name, or its
address or driver changes, the card says "… is another instrument now: confirm again": the earlier channel is still in the box, to
confirm in one press. A rename keeps the confirmation. A run already waiting in the queue on the old instrument does not start: the queue waits at its turn.

When every connection has a channel, press **Confirm connections**{.ui}. The card then folds to a **summary**
("gate → smu1 · a (back gate) · drain → smu1 · b") with an **Edit**{.ui} button. While a connection has no limits and you have not accepted to work without them, the card stays open (**Hide**{.ui} folds it). Until you confirm,
**Start**{.ui}, **Add to runs queue**{.ui} and **Repeat as a series…**{.ui} stay off and say **Confirm the connections first**{.ui}.
Only **Confirm connections**{.ui} saves the channels: a change you leave unconfirmed is forgotten when you leave the project.
A connection you confirmed as empty stays empty. A page whose connections are all as saved opens already confirmed.
In the terminal, `nanoapp run --data …` uses the channels confirmed here and never chooses one for you: without them it
refuses the run, unless you name each channel yourself, as in `--pick gate=smu1:a`.

??? note "Details: the kinds of connection"
    A connection takes one of three shapes:

    - **One channel**: a box with the channel, for example `lockin1 · ref`.
    - **One channel, or none**: the same box with **None**{.ui} first. Choosing it runs without that instrument, and the experiment
      leaves its columns out.
    - **A list**: a heading with the count it takes, for example **Sources (0 to 6)**, and a line per channel. **Add a DC source**
      adds a line with an empty box for you to choose in, **Take off**{.ui} removes one, <kbd>Alt ↑</kbd> <kbd>Alt ↓</kbd> move it and <kbd>Del</kbd>
      removes it. **No free channel.**{.ui} appears when all channels of that kind are in use.

    ![The connections of the lock-in measurement: a pick for each channel, with its own fields](../assets/pictures/run-lockin-wires.png)

    A pick carries **fields of its own** under its channel. In the picture each AUX OUT has **Use as** (**Fixed**, **Inner axis** or
    **Outer axis**) and fields that go with it: **Value** for a fixed source, **Start**, **Stop** and **Points** for
    an axis (see [fields that appear when needed](#when)). The queue and the run's record keep them like parameters;
    a series varies only parameters. The [lock-in measurement](lockin.md#wires) goes through each.

    A channel that can end two ways has **At the end**{.ui}: **Zero**{.ui} brings it back to 0 V when the run ends, **Keep on**{.ui} leaves
    it where it is. A channel that can only be kept on, such as a lock-in reference, does not ask. A channel kept on is shown
    "kept on at 0.500 V" on its line, and is [kept on](instruments.md#kept) on the instruments.

??? note "Details: a channel with no limits"
    A channel without limits says "No limits are set for this channel, so the run is refused." under its line, with
    **Work without limits…**{.ui}; see [Work without limits](instruments.md#no-limits).

### 2 Set up the run {#setup}

The parameters are the experiment's settings for one run (sweep range, step, wait…). Each field has the unit beside its value, and
often a line of help under it. Most are numbers; a few are a choice, a set of boxes, a switch or a text. A plugin's author sorts them under
**headings** (see [Put fields under headings](../write/form.md#headings)): the transfer curve has **Drain**, **Direction**, **Timing**
and **Gate sweep**. Fields without a heading come first, under no title.

Every field takes a fixed width in cells, so choosing a value never moves anything beside it:

- **A number**: the field with its unit inside. Where the author gave a range, a **slider** sits beside it (under it on a narrow form);
  the two always show the same value, and a value you type is not rounded to the slider's positions. Where the author gave a
  step, two small **arrows** appear at the end of the field; <kbd>↑</kbd> <kbd>↓</kbd> in the field and the mouse wheel do the same.
  Each press adds or takes off one step and stops at the minimum and maximum; what you type stays free.
- **A choice**: buttons side by side up to four options, a drop-down from five.
- **Several choices**: a box for each, ticked or not, in the author's order (the lock-in's **Read**: X, Y, R, θ). A
  field can ask for a least or most number ticked ("Tick at least 1") and stays red until it is right.
- **On or off**: a switch with its label (**Sweep back**).
- **A text**: **Name**{.ui} of a column, for example.

Fields that belong to a choice, such as **Start**{.ui}, **Stop**{.ui} and **Points**{.ui} under **Inner axis**, stay in its block: they stand
beside it when they fit, else on the line under it, and only that heading grows or shrinks. A switch and the field it turns on
share a line; switched off, the field's place stays empty. Headings of half the width stand side by side, two to a row; one
that needs more, and every heading when the window is narrow, takes a row of its own. The lines inside a heading wrap by cells.

The fields start from the parameters of your last run of this experiment in the project (the sample of the project's newest
run), or from the experiment's own defaults when there is none. **↺ Reset to defaults**{.ui}, at the top right of the card, sets every parameter to the
experiment's default and forgets chosen files (a file parameter has no default: choose it again with **Choose…**{.ui}).
Connections, **Name**, **Sample** and **Notes** stay as they are.

A sweep has two fields of its own. **Sweep back** is a switch: when on, the swept source goes to the end and
returns to where it started, and **Cycles** appears: how many times it goes there and back. A small drawing of the path shows
what you chose.

Under the parameters, before **About this run**{.ui}, the card shows **What it will do**{.ui} at its full width: every level the run sets, in order, with the number of
points and the time ("861 points · about 1 min"). It follows what you type. An experiment whose author wrote no `plan` shows no such box.

![A set-up ready to start: headings, the preview under them, and the buttons at the foot](../assets/pictures/run-confirm-form.png)

A wrong value is explained under its field, in red, and **Start**{.ui} stays off with a line naming the field. The section gets a
tick, **✓ Ready**{.ui}, when everything in it is right.

??? note "Details: what the page says about a field"
    | Message | What happened | What to do |
    |---|---|---|
    | **enter a value** | The field is empty. | Type a value. |
    | **not a number** | The text is not a number. | Type a number; the unit is not part of the text. |
    | **a whole number** | The parameter must be an integer, like 21. | Type a whole number. |
    | **at least 0.001 V** / **at most 100 V** | The value is below the lowest or above the highest the experiment accepts; the message shows the bound with its unit. | Type a value within the bound. |
    | **choose one of the list** | A list parameter holds no valid choice. | Choose one from the list. |
    | **not a parameter of this experiment** | The form holds a parameter the experiment does not have. | Press **↺ Reset to defaults**{.ui}, or open the experiment again. |
    | **not a valid value** | The experiment's own check refuses the field. Under a parameter the author's reason is not shown. | Change the value and the fields it depends on; see [the experiment's own checks](#own-problems). |
    | **Choose a file for “Pulse file”** | A file parameter has no file yet. | Press **Choose…**{.ui}. |
    | **must be a .csv file**, **pulses.csv is 14 MB, over the 10 MB limit**, **cannot be read: …**, **not a file on this computer**, **the file name cannot be used** | The file has the wrong ending, is too big, could not be opened (the system's reason follows), is not a local file, or its name is reserved or has forbidden characters. | Choose another file, or fix the one named. |
    | **changed on disk: read it again** | The file changed after it was read. | Press **Read again**{.ui}. |
    | **choose a channel**, **this channel is already used** | A connection has no channel, or the same channel is chosen twice. | Choose a different channel for it. |
    | **pick at least 2** / **pick at most 4** | A list holds fewer or more channels than the experiment accepts. | Add or take off lines. |
    | **smu1 · ch1 is not on the instruments** | The channel chosen earlier is no longer on the instruments. | Choose a channel again. |

    The **Set up the run**{.ui} tag turns red and says the reason ("2 values to fix" when there are several); the reason is also under the field itself.

#### About this run {#details}

**About this run**{.ui}, followed by **· optional**{.ui}, holds **Name**{.ui}, **Sample**{.ui} and **Notes**{.ui}; see [A run](run.md#details). They are saved
with the run and you can edit them later in Runs.

#### Start, add to the queue, repeat {#foot}

At the foot of the card:

- **Start**{.ui} (<kbd>Ctrl ↵</kbd>) makes one run now;
- **Add to runs queue**{.ui} (<kbd>Ctrl Shift ↵</kbd>) keeps a copy of this set-up to run after the others: see [the queue](run.md#queue);
- **Repeat as a series…**{.ui} adds one entry for each value of a parameter: see [a series](run.md#series).

While the connections are not confirmed, all three are off and the line **Confirm the connections first**{.ui} says why.

#### Fields that appear when needed {#when}

Some fields matter only for certain values of another: **Value** for a fixed source, **Start**, **Stop** and
**Points** for a swept one. Change **Use** and the fields change. A hidden field is not checked, not saved with the run
and not offered to a [series](run.md#series).

#### A parameter that is a file {#file}

A parameter can be a file, for example a list of gate values. **Choose…**{.ui} reads it once, so the experiment can check its
content; the field then shows the name and the size. The page says if the file cannot be read, is too big, or is of the wrong kind.

If the file changes on disk afterwards, the field says "changed on disk" and offers **Read again**{.ui}. Nothing changes until
it is pressed: the run uses exactly the form that was checked. At the start NanoApp copies the file into the run's folder.

#### The experiment's own checks {#own-problems}

Besides each field's limits, an experiment can check the form as a whole, for example that harmonic times frequency
stays within what a lock-in can do. A problem keeps **Start**{.ui} off. Under a connection it appears in red as the experiment's own reason. Under a parameter the field
only says "not a valid value": the author's reason is not shown there.
The check runs in the experiment's own program while you type, so the message may lag a moment.

#### Confirm before a run {#before-run}

Some experiments show a summary first. **Start**{.ui} (or <kbd>Ctrl ↵</kbd>) opens **Before this run**{.ui}, listing
what will happen: the sample, the number of points, the duration, which outputs will be on. The experiment makes the summary
while you wait.

- <kbd>Ctrl ↵</kbd> or **Start**{.ui} starts the run. <kbd>↵</kbd> alone does not: focus begins on **Cancel**{.ui}.
- **Cancel**{.ui} or <kbd>Esc</kbd> closes the dialog and starts nothing.

An experiment without a summary starts at once. The queue keeps the summary of each entry and asks again before the
entry starts; see [when the queue waits](run.md#hold).

### During a run {#during}

When the run starts, **Connections** and **Set up the run** fold into thin rows, each with its number and a grey summary of what it holds
(the summary shows only on a folded row; yes and no read as words). A click opens a row where it is, read-only. The
instruments are lent to the run, and the card says **Locked while measuring**{.ui}.

**＋ Queue another run**{.ui} on the folded set-up row opens, just below it, an editable copy of the next run. It is amber, shows the old value
beside each value you change, and has its own **＋ Add to runs queue**{.ui}; nothing is added until you press it, and **Cancel**{.ui} closes it. See
[Queue another run](run.md#queue-during).

**Live** takes the rest of the window. Under the plot, one line shows the live readings of the channels that are in use. See
[Read the plot](run.md#plot).

![A run going: the folded rows under the title, the plot and its readings](../assets/pictures/run-running.png)

## The experiments that ship with NanoApp {#shipped}

NanoApp brings the transfer curve and the output curve, FET analyses ([Analyse a run](analyse.md)) and two more things, described here:
a map of drain current and a simulated cryostat.

### Gate–drain map {#map}

**Gate–drain map** measures the drain current over a grid: the gate takes each value from **Gate from** to **Gate to**, and at each
gate value the drain is swept from **Drain from** to **Drain to**. It takes the connections `gate` and `drain`, both source meters.
Its fields sit under the headings **Gate**, **Drain**, **Lines** and **Timing**.

| Field | Meaning |
|---|---|
| **Gate from**, **Gate to**, **Gate step** | The gate values, one line of the map each. |
| **Drain from**, **Drain to**, **Drain step** | The drain values on each line. |
| **Lines** | **Raster**: the drain is swept the same way on every line, and walked back to the start between lines, at the speed of its limits (never in one jump). **Serpentine**: the drain is swept forwards and then backwards, line after line, and is never walked back. **Up and back**: at each gate value the drain is swept from start to stop and back to start, the gate held; each point is marked up or back, and the run gives two maps, one for the way up and one for the way back, so you can compare them. A small drawing beside **Lines** shows the drain's path over the first lines. |
| **Settling time** | The wait after each point is set, before it is read. |
| **Settling time per line** | The wait after the gate is moved, before a line starts. |

A map is capped at **4 000 000 points** (gate values times drain values). A form with more shows under **Drain step** how many it would be:
"The map would have 4040000 points (2020 lines of 2000); at most 4000000", and **Start**{.ui} stays off. Under **What it will do** you see the
number of points and lines and the estimated time; **Start**{.ui} then opens **Before this run**{.ui} ([Confirm before a run](#before-run)) with the same numbers and the settling times.

![The map filling in while the run goes](../assets/pictures/run-map.png)

The plot has two maps, i<sub>ds</sub> and i<sub>g</sub>, with a symmetric colour scale (the current changes sign across zero drain
bias), then i<sub>ds</sub> against V<sub>ds</sub>, one curve per gate value, and i<sub>ds</sub> against V<sub>g</sub>, one curve per drain value (see [A family of curves](run.md#families)).
An **Up and back** run has a second selector beside the plots, **Up**{.ui} and **Back**{.ui}: every plot then shows only that leg's points, while the run goes and on the Runs page.
The file has a column `leg` saying `up` or `back` for each point; an exported picture is written once per leg. The map
fills point by point as they arrive, even at 2000 × 2000 cells, and the window stays usable; the curves keep every line,
while the run goes and after it.

**Stop**{.ui} works at every point, not only between lines: the run ends within one point, and each channel then goes back to zero (see [A channel kept on](instruments.md#kept)).

### The simulated cryostat {#cryostat}

Like the simulated source meter, **Simulated cryostat** lets you try [a series over the temperature](run.md#series-temperature) with no hardware, and appears when **Simulated instruments**{.ui}
is **On**{.ui} (see [Try it with simulated instruments](instruments.md#simulated)). Its one channel, `sample`, starts at 300 K and follows the set point with a lag
and some noise: `CRYO::5` lags by 5 s and `CRYO::1` by 1 s. The limits are those of any temperature controller: **Maximum temperature**, in K, which
no set point may pass, and **Maximum rate**, in K/min, at which the set point is walked towards a far target.

Next: [make a run](run.md).
