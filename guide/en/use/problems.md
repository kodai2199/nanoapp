# When something goes wrong

!!! abstract "At a glance"
    NanoApp says what failed in plain words, where it happened: under a field, in a banner, on the line under a button. It changes
    nothing when it refuses. Find the symptom below; the exact sentences are in the **Details** blocks (`%1` is a name or a value
    NanoApp fills in).

- [The bench is not ready](#bench-problems): an instrument is missing, a channel or a limit is refused, outputs are not at zero.
- [A run does not start or failed](#run-problems): a refusal, a wrong value, a series, a run that stopped, the queue, saving.
- [A plugin does not show or work](#plugin-problems): no experiment in the list, a plugin that cannot be opened or prepared.
- [An update failed](#update-problems).
- [Other problems](#other-problems): the data folder, the settings file, names.

## The bench is not ready {#bench-problems}

### An instrument is missing or does not answer {#bench-instruments}

Nothing found, **Not reachable**{.ui} and **Not responding**{.ui} mean the same chain to check: cable, power, address. Then
**Search again**{.ui} (**By address**{.ui} for GPIB and USB), or **Try again**{.ui} on the card. A simulated instrument is missing
when **Simulated instruments**{.ui} is off in [Settings](settings.md#general). A damaged list or bench file is kept as a copy in the
folder the message names.

??? note "Details: the exact messages"
    | NanoApp says | Cause and fix |
    |---|---|
    | "Type a name first." / "Type an address first." / "Choose a model first." | The **Add instrument**{.ui} sheet needs it. Fill the field. |
    | "A name can use letters, digits, - and _ (40 at most)." | Change the name. |
    | "There is already an instrument called “%1”. Choose another name." | Names are unique on a PC. |
    | "%1 is already at this address." | That instrument is on the bench already. |
    | "GPIB and USB instruments cannot be searched: type the address" | Use **By address**{.ui}. |
    | "%1: nothing found" | The search found no instrument. Check cable and power, then **Search again**{.ui}, or give the address. |
    | **Not reachable**{.ui} | Nothing answers at the address; the reason follows. Check cable, power and address, then **Try again**{.ui}. |
    | **Not responding**{.ui} | The instrument was there and stopped answering. Check it, then **Try again**{.ui}. |
    | "%1 is simulated, turned off in Settings" | Turn **Simulated instruments**{.ui} **On**{.ui}, or give the role a real channel. |
    | "“%1” is not there any more." | The instrument was removed or renamed meanwhile. Look at the list again. |
    | "The list of instruments could not be read. A copy is kept in %1." | The PC's instruments file is damaged; the copy is in that folder. Check the list and add again what is missing. |
    | "The bench file of this project could not be read. A copy is kept in %1." | The same, for the roles of one project. Check channels and limits. |
    | "The bench could not be opened: %1" | The reason follows; check the instruments and the data folder. |

### A channel or a limit is refused {#bench-limits}

A channel serves one role, and a limit moves only while the output is at zero. A number that cannot be used is refused under its
field; **Largest jump**{.ui} must be above zero and **Wait between steps**{.ui} at most 60 s. A role without a channel, a connection
or limits is not ready: do what the line says, on the bench. See [Set the safety limits](bench.md#limits).

??? note "Details: the exact messages"
    | NanoApp says | Cause and fix |
    |---|---|
    | "Wait for the channel to arrive." | The channel is still going to a value. Wait, or press **Stop**{.ui}. |
    | "Bring outputs to zero first." | A channel cannot be changed, nor a limit cleared, while the output is away from zero. Press **All outputs to 0 V**{.ui}. |
    | "Below what the channel is at now (%1)." | **Maximum voltage**{.ui} cannot be lower than the channel's voltage. Bring the outputs to zero first. |
    | "Beyond the safety limit (%1)." | The value is above **Maximum voltage**{.ui}. Ask for less, or raise the limit. |
    | "A number, please." / "A finite number." / "Not below zero." / "Above zero." / "At most %1 s." | The field holds something unusable. |
    | "That channel is used by %1." | Choose another channel, or free it from the other role. |
    | "That instrument cannot do this role." / "There is no such channel (%1)." | Choose another channel. |
    | "%1 has limits already." | The warning about working without limits is only for roles without limits. |
    | "Read the warning first." / "Not yet: wait for the countdown." | In "Work without limits on gate?" (the role's name in place of `gate`) the button works after its countdown ("Available in 7 s"). |
    | "Choose a channel for %1 first." / "%1 is not connected." / "Set the limits of %1 first." | The role is not ready. |
    | "%1 has nothing to set." | That role has no voltage to set by hand. |
    | "Experiments disagree on how many channels %1 takes (%2 to %3). Change one of them." | Two experiments of the project give the role different list sizes. |
    | "%1 is one channel in one experiment and a list in another. Change one of them." | Same role, two shapes: change one experiment. |

### The bench is busy {#bench-busy}

Instruments, channels and limits do not change while outputs go to zero or a run uses the bench: wait for it to end, or stop the run.
If the bench's file cannot be written, check the free space and permissions of the data folder.

??? note "Details: the exact messages"
    | NanoApp says | Cause and fix |
    |---|---|
    | "Outputs are going to zero. Try again in a moment." | Wait for the outputs to arrive. |
    | "The bench is paused for a run." / "A run goes: wait for it to end." / "A run is using %1: wait for it to end." | Wait, or stop the run. |
    | "The bench is not open." | NanoApp is opening or closing the bench. Wait a moment. |
    | "Nothing was changed: the file could not be written (%1)." / "The system reported a problem: %1. Nothing was changed." | NanoApp could not write the bench's file. Look at the reason, the free space and the permissions of the data folder. |

### An output is not at zero {#not-at-zero}

A channel that may still carry a voltage is marked **NOT safe**{.ui} in a banner on every section of the project. Look at the
instrument, switch its output off if possible, then press **All outputs to 0 V**{.ui}; the banner goes when the channels are
confirmed at zero. Leaving a project with outputs away from zero opens **Some outputs are not at zero**{.ui}: **Stay**{.ui}
returns to the bench, **Try again**{.ui} asks again, **Leave anyway**{.ui} lets the instruments go after one last try at zero. See
[Bring the outputs to zero](bench.md#zero).

??? note "Details: the exact messages"
    - "%1 did not reach zero in time", "%1 could not be brought to zero", "The outputs could not be brought to zero";
    - "NanoApp could not confirm these channels at zero: %1. Check the instruments.";
    - "The bench did not close cleanly: check the instruments." and "The bench was still closing. Check the instruments.";
    - "%1 was lost with %2 at %3 %4: check the instrument": the value the channel was set to when the instrument stopped answering;
    - "Bring outputs to zero to clear this.": under the banner.

## A run does not start or failed {#run-problems}

### The run does not start {#no-start}

The line under **Start**{.ui} says why and often offers the button that fixes it. Its sentences are those of the
[experiments list](experiments.md#choose): no channel, an instrument not connected, limits missing or incomplete, an output not at
zero, a run already going, a plugin not prepared, or the bench busy. A channel kept on by an earlier run is zeroed on the bench
first; a queue waits for the same reason (see [A channel that is held](bench.md#held)).

??? note "Details: the other refusals"
    | NanoApp says | Cause and fix |
    |---|---|
    | "%1 needs this kind of instrument: %2 (not %3)" | The channel given to a role belongs to another kind of instrument; choose another on the [bench](bench.md#roles). |
    | "Could not start: a run is going" | One run at a time. Wait, or stop it. |
    | "The form cannot be changed while a run goes" | Wait for the run to end. Notes stay editable. |
    | "This experiment is not there any more" / "That experiment is not there any more: refresh" | The plugin was moved or removed. **Refresh**{.ui} in the experiments list. |
    | "The project is closing" | The project is being left. |
    | "Could not start: something went wrong inside NanoApp" | A fault of NanoApp, not of the form. Try again; if it repeats, copy the message for whoever looks after NanoApp. |
    | "Could not start: %1" | The reason follows. |
    | "Sources 1 held at 0.500 V: zero it on the bench" | An earlier run left the channel on and this run does not use it. **Zero**{.ui} on the bench, then start again. |
    | "The summary could not be made: %1" / "The summary stopped with an error: %1" | The experiment's program could not write its **Before this run**{.ui} summary; nothing started. Show the reason to whoever wrote the experiment. |
    | "The form changed while the summary was made: start again" | Press **Start**{.ui} again. |

### A value in the form is wrong {#wrong-value}

The message is under the field, and **Start**{.ui} stays off until every field is right. Correct the value, choose another file, or
fill the channel the **Channels**{.ui} card lacks (see [The Channels card](experiments.md#roles-card)).

??? note "Details: the exact messages"
    - "enter a value", "not a number", "a whole number", "at least %1", "at most %1", "choose one of the list": the value does not fit
      the field.
    - "%1 is not valid": the experiment's own check refused the value, and says why.
    - "choose a file", "must be a .csv file", "larger than 512 kB", "cannot be read: %1": the file field cannot take that file (the type
      and the size are examples; they depend on the field). "changed on disk: read it again": the file changed after it was chosen;
      press **Read again**{.ui}.
    - "choose a channel", "this channel is already used", "pick at least %1", "pick at most %1": a channel is missing or used twice, or
      a list has too few or too many.

### A series is wrong {#wrong-series}

The line under **Values**{.ui} in **Add a series**{.ui} says what is wrong: a list is `0.1, 0.2, 0.5` (with a decimal point) and a
range `0.1:0.5:0.1` (from:to:step). A series makes 200 runs at most.

??? note "Details: the exact messages"
    - "Type a list (0.1, 0.2, 0.5) or a range (0.1:0.5:0.1)";
    - "A range is three numbers, from:to:step, for example 0.1:0.5:0.1", "The step cannot be zero", "The step goes away from the end of
      the range";
    - "That makes %1 runs: too many for one series";
    - "%1 is below the lowest value, %2" and "%1 is above the highest value, %2": the experiment does not accept it;
    - "%1 is not one of: %2" and "%1 is not a whole number".

### A run stopped by itself {#stopped}

Press **Details**{.ui} on the run and read the message first (see [A run that fails](run.md#failed)).

- **Failed**{.ui}, with a safety limit named: the experiment asked for more than the limit. Raise the limit on the
  [bench](bench.md#limits) if the instrument can stand it, or change the value in the form.
- **Failed**{.ui}, with an instrument that stopped answering: check the instrument and the cable.
- **Failed**{.ui}, with a file and a line of the experiment's code: a bug in the code; send the message, file and line to its author.
- **Interrupted**{.ui}: NanoApp or the computer closed during the run. Look at the instruments: an output may have stayed where it was.

??? note "Details: the exact messages"
    - "gate: 30.0 V is beyond the limit of 25.0 V (max_voltage)": a safety limit, as an example.
    - "The project was closed and the run %1 was abandoned.": the project was left with **Leave anyway**{.ui} during a run.
    - "The run's program would not end." with "Instruments lent to the run and not given back: %1.": the program did not stop when asked.
      Look at the instruments and bring them to zero.

### The queue does not go on {#queue-waits}

The **Queue**{.ui} card says why, and nothing is dropped: see [When the queue waits](run.md#hold). Wait and try again for
"Could not add to the queue: the project is being left" and "Cannot edit while a run goes: the form is locked". "The entry could
not be put back into the queue and is lost" means an entry taken out to edit could not be put back; add it again.

### Saving, exporting and moving runs {#saving}

A run's folder stays even when its record cannot be read: **Show in the file manager**{.ui} opens it. For the permissions and free
space of the data folder, see [The data folder](settings.md#data-folder).

??? note "Details: the exact messages"
    | NanoApp says | Cause and fix |
    |---|---|
    | "The record of the run cannot be read." | The run's file is damaged. Open the folder with **Show in the file manager**{.ui}. |
    | "The run was written by another development version of NanoApp." | Open it with the version that wrote it; the folder is left as it is. |
    | "The folder cannot be written to." | Check permissions and free space of the data folder. |
    | "The run is not in the list any more." | Moved or removed outside NanoApp; the list is up to date now. |
    | "A run is going: it cannot be changed until it ends." | Wait. |
    | "Name and Sample are one line of at most 80 characters." | Shorten them. |
    | "The run is already in that project." / "This project does not offer the experiment of that run." / "That project is not there any more." | Choose another project in **Move to project…**{.ui}. |
    | "This system has no trash to move it to (%1), so nothing was removed. NanoApp never deletes outright." | Remove the folder in the file manager, if it is to go. |

## A plugin does not show or work {#plugin-problems}

### No experiment, or no instrument model, in the list {#no-plugin}

**No experiments installed yet**{.ui} in the experiments list, or **No instrument models to choose from**{.ui} on the bench, means
NanoApp found no plugin. Both screens name the folder it looks in: put the plugin's folder there and press **Refresh**{.ui}
(**Open folder**{.ui} shows it). The folders are also listed under **Plugins are looked for in**{.ui}; if none exists, NanoApp says
"No plugins folder exists yet": make it.

The simulated source meter is a plugin too, and shows only with **Simulated instruments**{.ui} **On**{.ui} in
[Settings](settings.md#general). With it on and no model still, the plugin is hidden or not ready: see
[Plugins in Settings](plugins.md#list).

### A plugin cannot be opened {#damaged}

A card tagged **Cannot be opened**{.ui} belongs to a damaged plugin, or one that declares no experiment
(**Not listed as an experiment**{.ui}). **Details**{.ui} (or <kbd>D</kbd>) says why. This is for whoever wrote the plugin; see
[Writing a plugin](../write/index.md).

### A plugin cannot be prepared {#not-prepared}

The first use builds the plugin's own environment (**Prepare**{.ui}; see [Why a plugin is prepared](plugins.md#environments)). If
that fails, the card or the Plugins page says why. The remedy is `uv` installed (the Doctor says how), a lock file made by the
plugin's author (`uv lock` in its folder), or Git installed for a plugin from Git.

??? note "Details: the exact messages"
    | NanoApp says | What to do |
    |---|---|
    | "The plugin cannot be prepared: uv is not installed" (card) | Install `uv`, then **Prepare**{.ui} again. |
    | "uv is not installed, and NanoApp needs it to prepare a plugin. The Doctor page says how to install it." (Plugins page) | The same. |
    | "Git is not installed. Install it (the Doctor page says how), then try again." | Install Git; it is needed to add or update a plugin from Git. |
    | "The plugin cannot be prepared: its lock file is out of date" / "The plugin’s lock file is out of date. Ask its author for a new one, or run “uv lock” in its folder, then prepare it again." | The author updates the lock file. |
    | "The plugin cannot be prepared: it has no lock file" / "The plugin has no lock file. Ask its author for one, or run “uv lock” in its folder, then prepare it again." | The same: the lock file is missing. |
    | "The plugin could not be prepared: %1" / "The plugin’s environment could not be built: %1" | The reason follows: read it. |
    | "Preparing was stopped." | Prepare again. |
    | "Something else is still being done. Try again when it ends." / "A run or the queue is using this plugin. Try again when it ends." | Wait for the busy sign to stop. |

## An update failed {#update-problems}

When an update fails, NanoApp puts the old version back and says so; **Show the log**{.ui} opens what happened, and the same
install line again repairs it (see [Install and update](install.md#updating)). The Updates page of Settings shows a red line for a
refusal.

??? note "Details: the exact messages"
    | NanoApp says | Cause and fix |
    |---|---|
    | "A run or the queue is going. Update when it ends." | Update ends runs and the queue. Wait. |
    | "There is no new version to update to." | Nothing newer is out. |
    | "NanoApp cannot update itself here. Use the command or the page shown." | Installed with a package manager or from a zip: use the command or the release page. |
    | "No update was ready to start. Try Update again." | Press **Update**{.ui} again. |
    | "NanoApp could not get what it needs to update safely: %1" | The reason follows; the installed version is left as it is. |
    | "The system refused: %1" / "Something went wrong: %1" | The reason follows; check permissions and disk space. |

## Other problems {#other-problems}

??? note "Details: the exact messages"
    | NanoApp says | Cause and fix |
    |---|---|
    | "NanoApp cannot use the data folder. Choose another folder in Settings, or change the folder’s permissions." | NanoApp cannot write where it keeps the work. See [The data folder](settings.md#data-folder). |
    | "NanoApp may not write there (%1)." | The chosen folder is read-only. Choose another. |
    | "The settings file %1 cannot be read, so the choice was not saved. Repair or remove that file." / "The settings file could not be read, so NanoApp started with the default settings. A copy of the file is kept in %1." | The settings file is damaged and the choices were reset; the old file is kept as a copy. |
    | "“%1” already exists here. Choose another name." | A user or project of that name exists. |
    | "This project is open. Leave it first, then rename it." / "A run is writing in this project. Wait for it to end, then rename it." | Rename a project only while it is closed and no run goes. |
    | "A name cannot contain a slash or a backslash." | Choose another name. |
    | "The number of runs changed while you were deciding (now %1). Nothing was removed; look again and confirm once more." | A run was made or removed meanwhile; confirm again. |
    | "Something went wrong: %1" / "Something went wrong. Nothing was changed." | A fault inside NanoApp. Try again; if it repeats, tell whoever looks after NanoApp what was done and what the message says. |
