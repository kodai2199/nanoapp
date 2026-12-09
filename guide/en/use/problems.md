# When something goes wrong

NanoApp says what went wrong in plain words, at the place where it happened: under a field, in a banner at the top of a screen,
or on the line under a button. This page lists the sentences you meet most and what to do. In the sentences, `%1` stands for a
name or a value that NanoApp fills in.

NanoApp changes nothing when it refuses something. Where a sentence says "Nothing was changed", the file or the instrument is
as it was before.

## Bench problems {#bench-problems}

### Instruments {#bench-instruments}

| NanoApp says | What it means and what to do |
|---|---|
| "Type a name first." / "Type an address first." / "Choose a model first." | The **Add instrument**{.ui} sheet needs it. Fill the field. |
| "A name can use letters, digits, - and _ (40 at most)." | Change the name of the instrument. |
| "There is already an instrument called “%1”. Choose another name." | Names are unique on a PC. |
| "%1 is already at this address." | That instrument is on the bench already. |
| "GPIB and USB instruments cannot be searched: type the address" | Use **By address**{.ui} in the **Add instrument**{.ui} sheet. |
| "%1: nothing found" | The search ended with no instrument. Check the cable and the power, then **Search again**{.ui}, or give the address. |
| **Not reachable**{.ui} | Nothing answers at the address. The reason follows it. Check the cable, the power and the address, then **Try again**{.ui}. |
| **Not responding**{.ui} | The instrument was there and stopped answering. Check it, then **Try again**{.ui}. |
| "%1 is simulated, turned off in Settings" | The instrument is a simulated one and you turned **Simulated instruments**{.ui} off. Turn it **On**{.ui} again, or give the role a real channel. |
| "“%1” is not there any more." | The instrument was removed or renamed meanwhile. Look at the list again. |
| "The list of instruments could not be read. A copy is kept in %1." | The file that holds the PC's instruments is damaged. NanoApp keeps a copy of the damaged file in that folder, so you can look at it. Check the list of instruments, and add again what is missing. |
| "The bench file of this project could not be read. A copy is kept in %1." | The same, for the roles of one project. Check the channels and the limits. |

### Channels and limits {#bench-limits}

| NanoApp says | What it means and what to do |
|---|---|
| "Wait for the channel to arrive." | The channel is still going to a value. Wait, or press **Stop**{.ui}. |
| "Bring outputs to zero first." | You cannot change the channel or clear a limit while the output is away from zero. Press **All outputs to 0 V**{.ui}. |
| "Below what the channel is at now (%1)." | **Maximum voltage**{.ui} cannot be lower than the voltage the channel has now. Bring the outputs to zero first. |
| "Beyond the safety limit (%1)." | You asked for more than **Maximum voltage**{.ui}. Ask for less, or raise the limit. |
| "A number, please." / "A finite number." / "Not below zero." / "Above zero." / "At most %1 s." | A limit field holds something it cannot use. **Largest jump**{.ui} must be above zero, **Wait between steps**{.ui} at most 60 s. |
| "That channel is used by %1." | A channel serves one role. Choose another, or free it from the other role first. |
| "That instrument cannot do this role." / "There is no such channel (%1)." | Choose another channel. |
| "%1 has limits already." | The warning about working without limits is for roles without limits. |
| "Read the warning first." / "Not yet: wait for the countdown." | In the dialog titled "Work without limits on gate?" (with the name of the role in place of `gate`), the button works after 10 seconds. |
| "Choose a channel for %1 first." / "%1 is not connected." / "Set the limits of %1 first." | The role is not ready. Do what it says, on the bench. |
| "%1 has nothing to set." | That role has no voltage to set by hand. |

### The bench is busy {#bench-busy}

| NanoApp says | What it means and what to do |
|---|---|
| "Outputs are going to zero. Try again in a moment." | Wait until the outputs arrive, then try again. |
| "The bench is paused for a run." / "A run goes: wait for it to end." / "A run is using %1: wait for it to end." | You cannot change instruments, channels or limits during a run. Wait, or stop the run. |
| "The bench is not open." | NanoApp is opening or closing the bench. Wait a moment. |
| "Nothing was changed: the file could not be written (%1)." / "The system reported a problem: %1. Nothing was changed." | NanoApp could not write the bench's file. Look at the reason, and at the free space and permissions of the data folder. |

### An instrument does not go to zero {#not-at-zero}

If NanoApp could not make a channel safe, it says so and does not hide it. You meet one of these:

- "%1 did not reach zero in time", "%1 could not be brought to zero", "The outputs could not be brought to zero";
- "NanoApp could not confirm these channels at zero: %1. Check the instruments.";
- "The bench did not close cleanly: check the instruments." and "The bench was still closing. Check the instruments.";
- "%1 was lost with %2 at %3 %4: check the instrument", which says what the channel was set to when the instrument stopped answering.

A channel that may still carry a voltage is marked **NOT safe**{.ui}, in a banner on every section of the project, until it is at
zero again. Look at the instrument itself, switch its output off if you can, then press **All outputs to 0 V**{.ui}. The banner goes
when the channels are confirmed at zero ("Bring outputs to zero to clear this.").

When you leave a project with outputs away from zero, the sheet **Some outputs are not at zero**{.ui} brings them back first. If
that fails, **Stay**{.ui} goes back to the bench, **Try again**{.ui} asks again, and **Leave anyway**{.ui} lets the instruments go.
Each instrument then makes one last try at zero. Use **Leave anyway**{.ui} only after you have looked at the instruments.

## Run problems {#run-problems}

### The run does not start {#no-start}

The line under **Start**{.ui} says why, and often offers the button that fixes it. The sentences are those of the
[experiments list](experiments.md#choose): no channel chosen, an instrument not connected, limits missing or incomplete, an output
not at zero, a run already going, a plugin not prepared, or "The bench is busy". "%1 needs this kind of instrument: %2 (not %3)"
means the channel you gave a role belongs to another kind of instrument; choose another on the [bench](bench.md#roles).

Other refusals:

| NanoApp says | What it means and what to do |
|---|---|
| "Could not start: a run is going" | Only one run goes at a time. Wait, or stop it. |
| "The form cannot be changed while a run goes" | Wait for the run to end. The notes stay editable. |
| "This experiment is not there any more" / "That experiment is not there any more: refresh" | The plugin was moved or removed. Press **Refresh**{.ui} in the experiments list. |
| "The project is closing" | You are leaving the project. |
| "Could not start: something went wrong inside NanoApp" | A fault of NanoApp, not of your form. Try again; if it keeps happening, copy the message and tell whoever looks after NanoApp. |
| "Could not start: %1" | The reason follows. |
| "Sources 1 kept on at 0.500 V: zero it on the bench" | An earlier run left that channel on, and this run does not use it. Press **Zero**{.ui} on the bench, then start again. A queue waits for the same reason. See [A channel that is kept on](bench.md#kept). |
| "The summary could not be made: %1" / "The summary stopped with an error: %1" | The experiment's own program could not write its **Before this run**{.ui} summary. Nothing started. The reason follows; show it to whoever wrote the experiment. |
| "The form changed while the summary was made: start again" | You changed a value while the summary was being made. Press **Start**{.ui} again. |

### A wrong value in the form {#wrong-value}

The message is under the field. **Start**{.ui} stays off until every field is right.

- "enter a value", "not a number", "a whole number", "at least %1", "at most %1", "choose one of the list": the value does not fit the
  field. Correct it.
- "%1 is not valid": the experiment's own check refused the value, and says why.
- "choose a file", "must be a .csv file", "larger than 512 kB", "cannot be read: %1": the file field cannot take that file. Choose
  another. "changed on disk: read it again" means the file changed after you chose it: press **Read again**{.ui}.
- "choose a channel", "this channel is already used", "pick at least %1", "pick at most %1": a channel of the **Channels**{.ui} card is
  missing, or used twice, or there are too few or too many in a list. See [The Channels card](experiments.md#roles-card).

### A wrong series {#wrong-series}

The line under **Values**{.ui} in the **Add a series**{.ui} dialog says what is wrong:

- "Type a list (0.1, 0.2, 0.5) or a range (0.1:0.5:0.1)";
- "A range is three numbers, from:to:step, for example 0.1:0.5:0.1", "The step cannot be zero", "The step goes away from the end of
  the range";
- "That makes %1 runs: too many for one series": 200 runs at most;
- "%1 is below the lowest value, %2" and "%1 is above the highest value, %2": the experiment does not accept it;
- "%1 is not one of: %2" and "%1 is not a whole number".

### A run that stopped by itself {#stopped}

- **Failed**{.ui}: the experiment stopped with an error, or an instrument stopped answering. Press **Details**{.ui} on the run and
  read the message first. See [A run that fails](run.md#failed).
  - If it names a safety limit (for example "gate: 30.0 V is beyond the limit of 25.0 V (max_voltage)"), you caused it: the
    experiment asked for more than the limit you set. Raise the limit on the [bench](bench.md#limits) if the instrument can
    stand it, or change the value in the form, then run again.
  - If it says an instrument stopped answering, look at the instrument and the cable, then run again.
  - Only when the message points to a file and a line of the experiment's code is it a bug in the code: send the message, the
    file and the line to whoever wrote the experiment.
- **Interrupted**{.ui}: NanoApp or the computer closed while the run went. Look at the
  instruments: an output may have stayed where it was.
- "The project was closed and the run %1 was abandoned.": you left the project with **Leave anyway**{.ui} while a run went.
- "The run's program would not end." with "Instruments lent to the run and not given back: %1.": the run's program did not stop
  when asked. Look at the instruments and bring them to zero.

### The queue does not go on {#queue-waits}

The card **Queue**{.ui} says why, and nothing is dropped: see [When the queue waits](run.md#hold). "Could not add to the queue: the
project is being left" and "Cannot edit while a run goes: the form is locked" are about the moment: wait, then try again. "The entry
could not be put back into the queue and is lost" means you took an entry out to edit it and it could not be put back; add it
again.

### Saving, exporting and moving runs {#saving}

| NanoApp says | What it means and what to do |
|---|---|
| "The record of the run cannot be read." | The run's file is damaged. The folder is still there: open it with **Show in the file manager**{.ui}. |
| "The run was written by another development version of NanoApp." | This version cannot read it. Open it with the version that wrote it; its folder is left as it is. |
| "The folder cannot be written to." | Check the permissions and the free space of the data folder. |
| "The run is not in the list any more." | It was moved or removed outside NanoApp. The list is up to date now. |
| "A run is going: it cannot be changed until it ends." | Wait for the run to end. |
| "Name and Sample are one line of at most 80 characters." | Shorten them. |
| "The run is already in that project." / "This project does not offer the experiment of that run." / "That project is not there any more." | Choose another project in **Move to project…**{.ui}. |
| "This system has no trash to move it to (%1), so nothing was removed. NanoApp never deletes outright." | Your system has no trash. Remove the folder yourself in the file manager, if you want it gone. |

## Plugin problems {#plugin-problems}

### No experiment, or no instrument model, in the list {#no-plugin}

Experiments and instrument models come in plugins. If the experiments list says **No experiments installed yet**{.ui}, or the bench
says **No instrument models to choose from**{.ui}, NanoApp found no plugin. Both screens say in which folder it looks: put the
plugin's folder there and press **Refresh**{.ui}. **Open folder**{.ui} shows the folder in the file manager. The folders are also
listed under **Plugins are looked for in**{.ui}. If no folder exists yet, NanoApp says so ("No plugins folder exists yet"): make it.

The simulated source meter is a plugin too, and it only shows when **Simulated instruments**{.ui} is **On**{.ui} in [Settings](settings.md#settings). If the bench still has no model with it on, NanoApp found no plugins folder, or the plugin is hidden or not ready: look at **Settings**{.ui}, **Plugins**{.ui} (see [Plugins in Settings](plugins.md)).

### A plugin that cannot be opened {#damaged}

A card tagged **Cannot be opened**{.ui} belongs to a damaged plugin, or one that does not declare an experiment (**Not listed as an experiment**{.ui}). Press **Details**{.ui} (or <kbd>D</kbd>) to read why. This is for whoever wrote the plugin; see
[Writing a plugin](../write/index.md).

### A plugin that cannot be prepared {#not-prepared}

The first time, NanoApp builds the plugin's own environment (**Prepare**{.ui}). If that fails, the card says why:

| NanoApp says | What to do |
|---|---|
| "The plugin cannot be prepared: uv is not installed" | Install `uv`, then press **Prepare**{.ui} again. |
| "The plugin cannot be prepared: its lock file is out of date" | The plugin's author must update its lock file (`uv lock` in the plugin's folder). |
| "The plugin cannot be prepared: it has no lock file" | The same: the plugin lacks its lock file. |
| "The plugin could not be prepared: %1" | The reason follows: read it. |

## Other problems {#other-problems}

| NanoApp says | What it means and what to do |
|---|---|
| "NanoApp cannot use the data folder. Choose another folder in Settings, or change the folder’s permissions." | NanoApp cannot write where it keeps your work. See [The data folder](settings.md#data-folder). |
| "NanoApp may not write there (%1)." | The folder you chose is read-only. Choose another one. |
| "The settings file %1 cannot be read, so the choice was not saved. Repair or remove that file." | Your settings file is damaged. |
| "The settings file could not be read, so NanoApp started with the default settings. A copy of the file is kept in %1." | The same: your choices were reset, and the old file is kept for you. |
| "“%1” already exists here. Choose another name." | A user or project of that name exists already. |
| "This project is open. Leave it first, then rename it." / "A run is writing in this project. Wait for it to end, then rename it." | Rename a project only while it is closed and no run is going. |
| "A name cannot contain a slash or a backslash." | Choose another name. |
| "The number of runs changed while you were deciding (now %1). Nothing was removed; look again and confirm once more." | A run was made or removed meanwhile. Look at the list and confirm again. |
| "Something went wrong: %1" / "Something went wrong. Nothing was changed." | A fault inside NanoApp. Try again; if it repeats, tell whoever looks after NanoApp what you did and what the message says. |
