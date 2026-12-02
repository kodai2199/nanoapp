# Experiments

An experiment is a kind of measurement, for example a transfer curve. Experiments come in plugins; NanoApp lists the ones it
finds. Each one has a form of values and a plot.

NanoApp comes with two experiments, the transfer curve and the IV curve, and with an instrument model, the simulated source
meter. They are plugins in the `plugins` folder of NanoApp itself, the first entry under **Plugins are looked for in**{.ui} at the
bottom of the Experiments screen. Plugins you add go in the `plugins` folder of your settings folder, the second entry. NanoApp
lists only the folders that exist.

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

Under the form, **Details (optional)**{.ui} lets you name the run; see [A run](run.md#details).

Next: [make a run](run.md).
