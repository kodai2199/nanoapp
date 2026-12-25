# When something goes wrong

!!! abstract "At a glance"
    NanoApp says what failed where it happened: under a field, in a banner, on the line under a button. A refusal changes
    nothing and is not retried: fix the cause, then repeat the action. Find the symptom below; the **Details** blocks explain
    the messages that need it (`%1` stands for a name or a number NanoApp fills in).

- [The instruments are not ready](#instruments-problems): an instrument does not answer, a channel or a limit is refused, outputs are not at
  zero.
- [A run does not start or failed](#run-problems): a refusal, a parameter, a series, a run that stopped, the queue, the runs list.
- [An analysis or a comparison is refused](#analysis-problems): a run still recording, a missing column, a plugin that is gone or that failed.
- [A plugin does not show or work](#plugin-problems): no experiment in the list, a plugin that cannot be opened or prepared.
- [An update failed](#update-problems).
- [Other problems](#other-problems): the data folder, the settings files, names.

## The instruments are not ready {#instruments-problems}

### An instrument is missing or does not answer {#instruments-instruments}

An instrument card says **Not reachable**{.ui} when connecting to it failed, and **Not responding**{.ui} when an instrument that
was connected stopped answering; the reason follows the label, in a few words so that it fits the card. The whole sentence is one step away: rest the
pointer on the line, or open the card's menu (the three dots, or the <kbd>Menu</kbd> key) and read the end of it. NanoApp
does not try again by itself: fix the cause, then press **Connect again**{.ui} on the card.

A search that ends in "No instruments found" ran, and no instrument answered. Press **Search details**{.ui} to see what each
driver found (**Nothing found**{.ui}, **Not searched**{.ui} with the reason, or **Could not search**{.ui} with the cause; the sheet
counts the drivers that could not search). Check the cable, the power and that the instrument's interface is switched on, then
**Search again**{.ui}, or add it **By address**{.ui}. The **Add instrument**{.ui} sheet says under each field what is missing or not
allowed.

??? note "Details: the messages"
    | Message | What happened | What to do |
    |---|---|---|
    | **Not reachable**{.ui}: … | Connecting failed. The reason says where: no answer in the time allowed (cable, power, address), an error of the driver, or a plugin environment that could not be prepared (worded as on the Plugins page: lock file, uv missing, build failed, too long). | Fix what the reason names, then **Connect again**{.ui}. For the environment, see [A plugin cannot be prepared](#not-prepared). |
    | **Not responding**{.ui}: … | The instrument was connected and stopped answering: a command timed out, or the plugin's program ended. A channel it had away from zero is now marked **NOT safe**{.ui}. | Check the instrument and the cable, **Connect again**{.ui}, then bring the outputs to zero (see [An output is not at zero](#not-at-zero)). |
    | "The plugin’s process …" (did not start within %1 s, ended before it was ready, did not answer “%1” within %2 s, said nothing for %1 s, ended while it was asked “%1”) | The program that runs the plugin's driver did not start, ended, or went silent. The end of what it wrote is quoted, marked as its own words. The same sentences appear on the **Add instrument**{.ui} sheet (under the model that could not be searched), on a card, and in a run's log as “%1 stopped answering: …”. | Check the instrument and the cable, then **Connect again**{.ui}. If the reason says the program ended at once, send what it quotes to whoever wrote the plugin. |
    | "The manifest of “%1” no longer matches its code (differs in: %2). Run “uv run python -m nanoapp_sdk sync” in %3." | The plugin's code was changed after its manifest was written, so its driver is not used. | Whoever looks after the plugin runs `uv run python -m nanoapp_sdk sync` in its folder; then **Connect again**{.ui}. |
    | "GPIB and USB instruments cannot be searched: type the address" | This model cannot look for instruments by itself, as usual for GPIB and USB. | Add it **By address**{.ui}. |
    | "%1 is already at this address." | %1, an instrument of the same model, already has this address on this PC. | Use %1, or correct the address. |
    | "Another NanoApp process is still using this instrument, or is bringing its outputs to zero. …" | Another NanoApp, or a program left from a NanoApp that closed while an output was away from zero, still holds it. | Wait for the outputs to reach zero or close the other NanoApp, then **Connect again**{.ui}. |
    | "“%1” has the same address and is using this instrument. …" | The instrument is on the list under two names, and one NanoApp uses it once. | Disconnect %1, then **Connect again**{.ui}. |
    | "NanoApp cannot reserve this instrument for itself, so it did not connect: …" | The small file that keeps a second NanoApp off the instrument could not be made or locked, for the reason quoted. | Fix what it says (rights or space in your user folder), then **Connect again**{.ui}. |
    | "There is already an instrument called “%1”. Choose another name." | Instrument names are unique on a PC, and upper and lower case count as the same. | Choose another name. |
    | "%1 is simulated, turned off in Settings" | The channel of a connection is on a simulated instrument, and **Simulated instruments**{.ui} is off, so the connection has no channel. | Turn **Simulated instruments**{.ui} **On**{.ui} in [Settings](settings.md#general), or choose a real channel. |
    | "The list of instruments could not be read. A copy is kept in %1." | The file listing this PC's instruments was damaged. NanoApp set it aside as %1 and started with an empty list. | Add the instruments again; the copy shows what was there. |
    | "The instruments could not be opened: %1" | Opening the instruments failed for the reason %1, and the instruments stay closed: every action on it answers "The instruments are not open." | Fix the reason, then open the project again. |

### A channel or a limit is refused {#instruments-limits}

A number that cannot be used is not saved, and the message under its field says why: **Largest jump**{.ui} must be above
zero, **Wait between steps**{.ui} at most 60 s, a limit not below zero. Two rules explain most other refusals: a channel serves one connection, and while a
channel is away from zero NanoApp will not change its channel, clear its limits, or disconnect or remove its instrument. See
[Set the safety limits](instruments.md#limits).

??? note "Details: the messages"
    | Message | What happened | What to do |
    |---|---|---|
    | "Wait for the channel to arrive." | The channel is still moving, step by step, to a value, or back to zero after a stop. Its settings are locked until it gets there. | Wait until it has arrived. |
    | "Bring outputs to zero first." | The channel is away from zero: kept on by a run, or at an unknown level after a failure. | Press **Zero**{.ui} on the channel's row, or **All outputs to 0 V**{.ui}, then repeat. |
    | "Below what the channel is at now (%1)." | The **Maximum voltage**{.ui} typed is lower than the channel's present output, %1. | Lower the output first, then the limit. |
    | "Beyond the safety limit (%1)." | A voltage asked by a run is larger in size than **Maximum voltage**{.ui}, %1; a negative voltage counts by its size. Nothing was set. | Ask less, or raise the limit if the device can take it. |
    | "this channel is already used" | One channel serves one connection, and another connection has it. | Choose another channel. |
    | "The instrument lacks what the experiment needs: …" | The instrument's model does not offer what the connection needs. | Choose a channel of a suitable instrument. |
    | "Read the warning first." / "Not yet: wait for the countdown." | Working without limits needs the warning read: its button works only when the countdown ("Available in 7 s") ends, and the warning starts over if the limits change meanwhile. | Open **Work without limits…**{.ui} again and wait for the countdown. |

### The instruments are busy {#instruments-busy}

While a run uses the instruments, or while outputs are being brought to zero, NanoApp refuses changes to instruments, channels and
limits. Nothing is changed and nothing is retried: repeat the action when the instruments are free.

??? note "Details: the messages"
    | Message | What happened | What to do |
    |---|---|---|
    | "Outputs are going to zero. Try again in a moment." | A zero is under way (**All outputs to 0 V**{.ui}, or the one NanoApp makes when leaving a project), stepping the channels down to 0 V, and the action needs those channels. | Wait until **All outputs to 0 V**{.ui} no longer shows the time left, then repeat. |
    | "A run goes: wait for it to end." / "A run is using %1: wait for it to end." | The instruments, or %1, are lent to the running experiment, and no one else may touch them until it gives them back. | Wait for the run to end, or stop it. |
    | "The instruments are not open." | The instruments are still opening or already closing, or opening it failed ("The instruments could not be opened" says why). | Wait a moment; if it does not open, fix the reason and open the project again. |
    | "Nothing was changed: the file could not be written (%1)." / "The system reported a problem: %1. Nothing was changed." | Saving the change to the instruments list or to the project's instruments file failed for the reason %1, and NanoApp undid the change. | Free some space or fix the permissions of the [data folder](settings.md#data-folder), then repeat. |

### An output is not at zero {#not-at-zero}

NanoApp marks a channel **NOT safe**{.ui} when it cannot be sure the output is at 0 V: the instrument stopped answering while the
channel was on, a run ended without confirming it safe, or a zero failed. The banner shows on every section of the project and
stays until NanoApp reads back zero on that channel, which it can do only through a connected instrument.

1. Look at the instrument: the output may still carry the voltage the banner names. Switch it off on the instrument if that is
   safe.
2. If the instrument is not connected, press **Connect again**{.ui} on its card; the banner then says "%1 is back.".
3. Press **All outputs to 0 V**{.ui} (the banner's **Try again**{.ui} starts the same zero). The banner goes when the channels
   reach zero.

Leaving a project, NanoApp first brings every output to zero by itself (**Bringing outputs to zero…**{.ui}). Only if that zero
fails does **Some outputs are not at zero**{.ui} open: **Stay**{.ui} goes back to the instruments, **Try again**{.ui} runs the zero
once more, **Leave anyway**{.ui} lets the instruments go after each driver's last attempt, so the outputs may stay on. See
[Bring the outputs to zero](instruments.md#zero).

??? note "Details: the messages"
    | Message | What happened | What to do |
    |---|---|---|
    | "%1 was lost with %2 at %3 %4: check the instrument" | Instrument %1 stopped answering while the role %2 was set to %3 %4, the last value sent (not measured). The output may still be there. | Reconnect with **Connect again**{.ui}, check the output, then **All outputs to 0 V**{.ui}. |
    | "The level of %1 on %2 is not known: check it at the instrument" | Instrument %2 stopped answering, or a run ended badly on it, before the app knew what the channel of %1 was at. An output may be on. | Look at the instrument, reconnect with **Connect again**{.ui}, then press **All outputs to 0 V**{.ui}. |
    | "%1 could not be brought to zero: …" | A step of the zero failed for the role %1; the reason is the driver's. | Check the instrument, switch its output off if needed, and zero again. |
    | "%1 did not reach zero in time" | The project was being left and the zero of %1 was still going after 60 s. NanoApp let the instrument go; its driver made one last attempt. | Check the output on the instrument. |
    | "The outputs could not be brought to zero: …" | The zero itself failed or took more than 90 s; NanoApp does not know which channels reached zero. | Check every instrument, then zero again. |
    | "NanoApp could not confirm these channels at zero: %1. Check the instruments." | Shown once, after the project was left with channels still on: the instruments are let go, and the channels %1 were not confirmed at 0 V. | Check those outputs on the instruments. |
    | "The instruments did not close cleanly: check the instruments." / "The instruments were still closing. Check the instruments." | Closing the instruments was interrupted, or was still going when the project closed. NanoApp does not know the state of the outputs. | Check the outputs on the instruments. |

## A run does not start or failed {#run-problems}

### The run does not start {#no-start}

The reason is a red tag on the card that holds it (**Connections**{.ui} for a channel, an instrument or its limits, **Set up the run**{.ui} for a value), with the button that fixes it beside the tag; a reason no card holds (a run going elsewhere, a plugin
not prepared) is a line under **Start**{.ui}. Its sentences are those of the
[experiments list](experiments.md#choose): no channel, an instrument not connected, limits missing, an output not at zero, a run
already going, a plugin not prepared, or the instruments busy. A refused start changes nothing: no instrument is taken, no run folder is
made.

??? note "Details: the other refusals"
    | Message | What happened | What to do |
    |---|---|---|
    | "%1 kept on at %2: zero it on the instruments" | An earlier run ended with this channel kept on, and this run does not use it. NanoApp does not zero it by itself. | Press **Zero**{.ui} on that channel on the instruments, or give the channel to this run, which then starts from %2 (see [A channel kept on](instruments.md#kept)). |
    | "%1 needs this kind of instrument: %2 (not %3)" | The channel given to the role %1 belongs to an instrument of kind %3, and the experiment wants %2. | Give the role another channel in [Connections](experiments.md#connections). |
    | "%1 is a list of channels in this experiment; the instruments give it one" / "%1 needs at least %2 channels; the instruments give %3" / "%1 points at channel “%2” of %3, which has: %4" | The instruments and the experiment do not agree on the role %1: one channel where a list is wanted, too few or too many channels, or a channel the instrument does not have. The same sentence is said in the experiments list and in the queue. | Fix the role in [Connections](experiments.md#connections). |
    | "%1 is not on these instruments" / "%1 is not connected" / "%1 is bound to %2, which this PC does not have" / "%1 refused the run. The instrument says: “…”" | A queued run, or a run started a moment after the instruments changed, found an instrument gone, not connected, missing on this PC or unwilling. What the instrument said is quoted apart. Nothing is left running. | Look at the instrument on the [instruments](instruments.md) page and start again. |
    | "The run cannot be saved: …" / "The notes could not be written: the record is closed" | The run folder could not be made or written; the system's reason is quoted. Nothing started. | Free space or fix the project folder's rights, then start again. |
    | "Could not start: a run is going" | One run at a time, and one is going. | Wait for it to end, or stop it. |
    | "This experiment is not there any more" / "That experiment is not there any more: refresh" | Since the list was read, the experiment's plugin was moved or removed, or can no longer be read. | **Refresh**{.ui} in the experiments list; if the experiment does not come back, see [A plugin cannot be opened](#damaged). |
    | "The project is closing" | The project is being left, so nothing more starts in it. | To go on, choose **Stay**{.ui} in the leaving sheet, or open the project again. |
    | "The summary stopped with an error: %1" | The experiment's own code that writes **Before this run**{.ui} failed, or its program did not answer. Nothing started. | If %1 names a file and a line, send it to whoever wrote the experiment; if it speaks of time or the environment, try again. |
    | "The summary was refused: %1" | The experiment does not accept one of its parameters for this run; %1 names it and says why. | Correct that parameter and press **Start**{.ui} again. |
    | "The form changed while the summary was made: start again" | A parameter, a channel or the instruments changed while **Before this run**{.ui} was being made. | Press **Start**{.ui} again. |
    | "The summary could not be made: %1" / "Could not start: something went wrong inside NanoApp" | A fault of NanoApp, not of the form or the experiment. Nothing started. | Try again; if it repeats, give the message and the log (Settings, **Doctor**{.ui}) to whoever looks after NanoApp. |

### A parameter is refused {#wrong-value}

The message is under the parameter's field, and **Start**{.ui} stays off while any field is wrong; the **Set up the run**{.ui} tag turns red and says the reason, or how many values to fix. The messages say what the field takes: "enter a value", "a whole number", "at least %1",
"choose one of the list". For channels: "choose a channel", "this channel is already used", "pick at least %1". See
[Connections](experiments.md#connections).

??? note "Details: file fields"
    - "Choose a file for “Pulse file”": a file parameter has no default, so one must be chosen.
    - "must be a .csv file" and "pulses.csv is 14 MB, over the 10 MB limit": the type and the size the field accepts (these two are examples; they depend
      on the experiment).
    - "cannot be read: %1": the system refused to open the file; %1 says why.
    - "changed on disk: read it again": the file changed after it was read, and the run would still use the old content. Press
      **Read again**{.ui}.

### A series is wrong {#wrong-series}

The line under **Values**{.ui} in **Add a series**{.ui} says what is wrong, and nothing is queued until it is right. A list is
`0.1, 0.2, 0.5`; with decimal commas, separate it with semicolons: `0,1; 0,2; 0,5`. Commas with no space after them separate a
list only when there are three values or more, as `1,2,3`, or every value has its point, as `0.5,1.5`: `0,5` alone is refused, and the line says both ways to write it.
A range is `from:to:step`, as `0.1:0.5:0.1`,
and includes its end when
the steps land on it. A series makes 200 runs at most, and each value must be one the parameter accepts.

??? note "Details: the messages"
    - "The step goes away from the end of the range": the step's sign is wrong, as in `0.5:0.1:0.1`. Make it negative to go
      down: `0.5:0.1:-0.1`.
    - "%1 is below the lowest value, %2" and "%1 is above the highest value, %2": %1 is the first value outside what the
      parameter accepts, %2 its bound. Shorten the range.
    - "%1 is not a number parameter": only number parameters can be stepped. Choose another parameter.

### A run stopped by itself {#stopped}

Open the run with **Details**{.ui} and read its message first (see [A run that fails](run.md#failed)). The points taken until then
are kept in both cases.

- **Failed**{.ui}: the experiment ended with an error. NanoApp then tried to bring each output to zero, a channel set to
  **Keep on**{.ui} included; the tag **NOT safe**{.ui} next to
  **Failed**{.ui} means it could not confirm one, and the instruments show it (see [An output is not at zero](#not-at-zero)). The message says the cause:
    - a safety limit, as "gate: 30.0 V is beyond the limit of 25.0 V (max_voltage)": the experiment asked more than the limit, and
      the instrument was not moved to it. Lower the parameter, or raise the limit on the [instruments](instruments.md#limits) if the device
      can take it.
    - an instrument that stopped answering: check the instrument and the cable.
    - a file and a line of the experiment's code: a bug in the experiment. Send the message, file and line to its author.
- **Interrupted**{.ui}: NanoApp or the computer stopped during the run, so nothing brought the outputs to zero. Check the
  instruments, then zero them on the instruments.

??? note "Details: leaving during a run"
    Leaving a project while a run goes asks to stop it first (**Stop and leave**{.ui}). If the run has not ended after 10 s,
    **Leave anyway**{.ui} appears: it ends the experiment's program without waiting, and the run is recorded failed and NOT safe.
    The sheet then lists what may need a look:

    - "The project was closed and the run %1 was abandoned.": the run did not end and was left. Its points are kept.
    - "The run's program would not end.": the program could not be stopped. **Leave anyway**{.ui} again closes the project
      regardless.
    - "Instruments lent to the run and not given back: %1.": NanoApp can no longer reach these instruments and did not zero them.
      Switch their outputs off on the instruments.

### The queue does not go on {#queue-waits}

The **Queue**{.ui} card says why it waits, and nothing is dropped: see [When the queue waits](run.md#hold).

??? note "Details: the messages"
    | Message | What happened | What to do |
    |---|---|---|
    | "Could not add to the queue: the project is being left" | The project is closing, so the queue cannot change. | To go on, choose **Stay**{.ui} in the leaving sheet, then add again. |
    | "Cannot edit while a run goes: the form is locked" | Editing an entry loads its parameters into the form, and the form is locked during a run. The entry stays queued, unchanged. | Edit it when the run has ended. |
    | "The entry could not be put back into the queue and is lost" | An entry taken out to edit could not be put back, and its parameters are not in the form either. | Add it again from the experiment's page. |

### The runs list {#saving}

A run's folder stays even when its record cannot be read: **Show in the file manager**{.ui} opens it. For the permissions and
free space of the data folder, see [The data folder](settings.md#data-folder).

??? note "Details: the messages"
    | Message | What happened | What to do |
    |---|---|---|
    | "The record of the run cannot be read." | The run's `run.json` is damaged, missing, or from another development version. NanoApp does not repair it; the data files stay. | Look at the folder with **Show in the file manager**{.ui}. |
    | "The run's data file (points.parquet) is missing. …" | The run's `points.parquet` was moved or removed outside NanoApp: the run does not open and is not exported. | Put the file back in the run's folder. |
    | "The system said: %1" | Saving the details or moving runs failed for the system's reason %1. Runs already moved stay moved. | Fix the reason (permissions, free space), then repeat. |
    | "The run is not in the list any more." | The folder was moved or removed outside NanoApp; the list is now up to date. | None. |
    | "A run is going: it cannot be changed until it ends." | That run is being measured. | Wait for it to end. |
    | "Name and Sample are one line of at most 80 characters." | A line break, or more than 80 characters. | Shorten them. |
    | "The run is already in that project." / "That project is not there any more." | One of the runs is already in the chosen project, so nothing moved; or the project was removed or renamed meanwhile. | Choose another project in **Move to project…**{.ui}. |

### An analysis or a comparison is refused {#analysis-problems}

The sheet of **Analyse…**{.ui} says it on a line under its list, the form of an analysis on a line under its fields, and a
comparison on a line under its buttons. It names the run, the column or the analysis it is about, in the language of the
window. A refusal changes nothing: fix the cause, then ask again. When an analysis starts and then fails, the form says
*The analysis failed.* and then, apart and in quotes, what the plugin itself said (*The plugin says: “…”*): that part is
the plugin author's, in whatever language they wrote it, and is the place to look for the cause.

??? note "Details: the messages"
    | Message | What happened | What to do |
    |---|---|---|
    | "“%1” is still being recorded; analyse it once it has finished." / "Could not compare the runs: run %1 is still being recorded; compare it once it has finished." | Run %1 is still being measured, so its table is not complete. | Wait for the run to end, then ask again. |
    | "“%1” needs at least %n run(s)." / "“%1” takes at most %n run(s)." | Analysis %1 was given fewer or more runs than it accepts. | Select the right number of runs. |
    | "“%1” needs a column in %2 for “%3” in every run." | An input of the analysis, %3, finds no column in unit %2 in one of the runs. | Choose runs that measured it, or pick another column in the form. |
    | "“%1” has no column “%2”." / "In “%1” the column “%2” is in %3, but the analysis needs %4." / "In “%1” the column “%2” holds text, not numbers." | The column picked in the form is not in run %1, is in another unit, or is not a number column. | Pick another column in the form. |
    | "The analysis has no input “%1”; its inputs are: %2." / "No column was chosen for “%1”." | The analysis was asked about an input it does not declare, or an input was left without a column. | Pick a column for every input. If the plugin was changed meanwhile, open the form again. |
    | "A run could not be read. The reader says: “…”" / "A run was written by a version of NanoApp that this one cannot read." / "“…” is not there any more." | The record or the table of a run is damaged, comes from another development version, or the folder was moved. | Look at the run in [The runs list](#saving); leave it out of the selection. |
    | "There is no plugin named “%1”. Plugins found: …" (and the other lines about the plugin) | The plugin that made the analysis is not installed, or cannot be used. | See [A plugin does not show or work](#plugin-problems). |
    | "An analysis is running: wait for it to end." | One analysis at a time. | Wait, or press **Stop**{.ui} in its form. |
    | "The analysis failed. The plugin says: “…”" | The analysis ran and raised an error. | Read the quoted text; send it to whoever wrote the plugin. The failed result is kept with its log. |

## A plugin does not show or work {#plugin-problems}

### No experiment, or no instrument model, in the list {#no-plugin}

Experiments and instrument models come in plugins. **No experiments installed yet**{.ui} means no plugin NanoApp found offers an
experiment; **No instrument models to choose from**{.ui}, on the instruments, means none offers an instrument model. Both screens name
the folders NanoApp looks in: put the plugin's folder in one of them and press **Refresh**{.ui} (on the experiments screen,
**Open folder**{.ui} opens it), or add the plugin in [Settings](plugins.md#list). "No plugins folder exists yet" means none of
these folders exists: adding the plugin in Settings is then the simplest way.

A normal install brings NanoApp's own plugins, so an empty list there usually means they were hidden in Settings. The simulated
source meter shows only with **Simulated instruments**{.ui} **On**{.ui}: the instruments offer **Show simulated instruments**{.ui}.

### A plugin cannot be opened {#damaged}

A card marked **Cannot be opened**{.ui} and **Not listed as an experiment**{.ui} belongs to a plugin NanoApp could not read.
**Details**{.ui} (or <kbd>D</kbd>) shows the reason and the plugin's file. The usual reasons, for whoever looks after the plugin:

- its `pyproject.toml` is invalid: the reason names the line;
- an experiment or a driver is in the code and not in the manifest (a plugin from Git): run `python -m nanoapp_sdk sync` in the plugin's folder;
- two folders hold a plugin of the same name: NanoApp ignores the second; remove or hide one.

Then press **Prepare again**{.ui} on its row in [Settings](plugins.md#list). See [Writing a plugin](../write/index.md).

### A plugin cannot be prepared {#not-prepared}

Before its first use a plugin gets its own Python environment, which `uv` builds from the plugin's lock file, `uv.lock` (see
[Why a plugin is prepared](plugins.md#environments)). The first build downloads packages, so it needs the internet. If it fails,
the card and the Plugins page of Settings say why.

??? note "Details: the messages"
    | Message | What happened | What to do |
    |---|---|---|
    | "The plugin cannot be prepared: uv is not installed" / "uv is not installed, and NanoApp needs it to prepare a plugin. The Health page says how to install it." | NanoApp found no `uv`, neither beside itself nor on the system. A plugin already prepared works without it. | Install `uv` (the **Doctor**{.ui} page says how), then **Prepare**{.ui} again. |
    | "The plugin cannot be prepared: its lock file is out of date" | The plugin's `uv.lock` does not match the packages its `pyproject.toml` asks for, and NanoApp builds only from an exact lock. | Whoever looks after the plugin runs `uv lock` in its folder; then **Prepare**{.ui} again. |
    | "The plugin cannot be prepared: it has no lock file" | The plugin's folder has no `uv.lock`. | The same: `uv lock` in its folder. For a plugin from Git, its author adds the file to the repository. |
    | "The plugin could not be prepared. uv says: “%1”" / "The plugin’s environment could not be built. uv says: “%1”" | `uv` failed. %1 is the end of its own output, quoted as it wrote it (its lines on one line, joined with “ / ”, from its first “error” on): most often no internet, a package that cannot be found, or a Python version it cannot get. | Fix what %1 names (usually, connect to the internet), then prepare again. |
    | "The plugin could not be prepared: it took too long." / "Building the plugin’s environment took too long and was stopped." | `uv` took more than 10 minutes; what it had written by then follows, quoted. | Check the internet connection, then prepare again. |
    | "Git is not installed. Install it (the Health page says how), then try again." | Adding, updating or checking a plugin from Git needs the `git` program. | Install Git, then repeat. |
    | "Git could not do it: %1" | Git ran and failed; %1 is its message, as a wrong address or no network. | Fix the address or the connection, then repeat. |
    | "Something else is still being done. Try again when it ends." | The Plugins page does one job at a time, and one is running (a download, a build, a check for updates). | Wait for it to end, then repeat. |
    | "A run, the queue, an analysis or an instrument is using this plugin. Try again when it ends." | A plugin cannot change while a run, a queue entry, an analysis or, for a driver, an instrument connected or left on uses it. | Let the run, the queue and the analysis end; for a driver, leave the project so the instruments close. Then repeat. |

## An update failed {#update-problems}

**Update**{.ui} prepares the new version, closes NanoApp and installs it; the next start says how it went. "The update to %1
failed: %2. %3 is still here." means the install failed and the previous version was put back. If the message ends with "could
not be put back: run the install line again", do that (see [Install and update](install.md#updating)). **Show the log**{.ui}
opens the folder with the update's log.

??? note "Details: refusals"
    The Updates page of Settings gives a refusal on a red line; nothing was installed.

    | Message | What happened | What to do |
    |---|---|---|
    | "A run or the queue is going. Update when it ends." | Updating closes NanoApp, which would end the run and the queue; it is also refused while an update is being prepared or NanoApp is looking for a new version. | Let the run and the queue end, or wait a moment, then **Update**{.ui} again. |
    | "There is no new version to update to." | No newer version is out, or it was hidden until the next one. | None. |
    | "NanoApp cannot update itself here. Use the command or the page shown." | This copy came from a zip, an AppImage or a package manager (Homebrew, AUR, winget), which update it their way. | Run the command shown, or download the new version from the page. |
    | "No update was ready to start. Try Update again." | Nothing was prepared to install, for instance after choosing to stay when NanoApp asked to close. | Press **Update**{.ui} again. |
    | "NanoApp could not get what it needs to update safely: %1" | Before installing, NanoApp downloads the parts lists of the new version and of this one, so a failed update can be undone. A download failed (%1 says which and why), or this copy is not a release. | Check the connection and try again. A development copy is updated by hand. |
    | "The system refused: %1" | The system refused a step of the update, as writing in the temporary folder. | Check free space and permissions, then repeat. |

## Other problems {#other-problems}

??? note "Details: the messages"
    | Message | What happened | What to do |
    |---|---|---|
    | "NanoApp cannot use the data folder. Choose another folder in Settings, or change the folder’s permissions." | The data folder, where users, projects and runs are kept, lacks permissions, or a file stands where it should be. Meanwhile **New user**{.ui} and **New project**{.ui} are off. | Choose another folder in [Settings](settings.md#data-folder), or fix the folder's permissions (or connect the drive it is on). |
    | "NanoApp may not write there (%1). Choose another folder, or change the folder’s permissions." | Writing failed for the system's reason %1 (read-only, disk full): in a folder just chosen as the data folder, which is then not used, or while creating a user or a project. | Choose another folder, or fix the reason. |
    | "The settings file could not be read, so NanoApp started with the default settings. A copy of the file is kept in %1." | NanoApp's own settings file (data folder, language, window) was damaged. NanoApp started with the defaults and kept the damaged file as %1. | Choose the data folder again if it was not the default, then the other settings; the copy holds the old values. |
    | "The settings file %1 cannot be read, so the choice was not saved. Repair or remove that file." | The user's own settings file, %1, is damaged. The choice just made lasts only until NanoApp closes. | Repair the file or delete it (NanoApp writes a new one), then choose again. |
    | "“%1” already exists here. Choose another name." | A user or a project of that name exists; upper and lower case count as the same. | Choose another name. |
    | "This project is open. Leave it first, then rename it." / "A run is writing in this project. Wait for it to end, then rename it." | Renaming a project renames its folder, which cannot happen while it is open or a run writes in it. | Leave the project, or let the run end, then rename it. |
    | "The number of runs changed while you were deciding (now %1). Nothing was removed; look again and confirm once more." | A run was made, ended or removed between opening the removal and confirming it. | Read the new number and confirm again. |
    | "This system has no trash to move it to (%1), so nothing was removed. NanoApp never deletes outright." | Removing a user or a project moves its folder to the trash, and this system has none. | If it must go, delete the folder in the file manager. |
    | "Something went wrong: %1" / "Something went wrong. Nothing was changed." | An unexpected error inside NanoApp, written in the log with its details. | Try once more; if it repeats, give the message and the log (Settings, **Doctor**{.ui}) to whoever looks after NanoApp. |
