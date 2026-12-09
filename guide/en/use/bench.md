# The bench

The **Bench**{.ui} is where you tell NanoApp what is on your table. It has two parts:

- **Instruments · this PC**: the instruments connected to this computer. Every project on this computer sees the same list.
- **Roles · this project**: which channel of which instrument plays which part in this project, each with its safety limits.
  A role is a name an experiment uses for something it needs, for example `gate` and `drain` for a transfer curve.

An experiment starts only when every role it needs has a channel, the instrument is connected, and the limits are set.
Under the title, the bench always says what to do next, for example **Next: add an instrument.**; the big button at the
top right does that step. On an empty bench the three steps are numbered cards: **Add an instrument**{.ui},
**Choose channels**{.ui} and **Set limits**{.ui}.

Once the first instrument is on the bench, the cards go away. Three buttons under the title, 1 **Instruments**{.ui},
2 **Roles**{.ui} and 3 **Safety limits**{.ui}, jump to each part, and show a tick when that part is done; when all three are done they go away. The big
button changes with the step: **Choose channel**{.ui}, then **Set limits**{.ui}, then **Choose experiment**{.ui}.

![A bench that is ready](../assets/pictures/bench.png)

## Turn on the simulated instruments {#simulated}

You can learn everything on this page without hardware. NanoApp ships a **simulated source meter**: a pretend instrument
that answers like a real one, with three channels: `a` and `b` are the gate and the drain of a made-up transistor, and `c` is a diode. Everything it makes is tagged **Simulated**{.ui}.

It is off at first. While it is off and no other instrument model is installed, an empty bench says
**No instrument models to choose from**{.ui}. Turn it on in one of two ways:

- press **Show simulated instruments**{.ui} on that empty bench; or
- press <kbd>Ctrl ,</kbd> to open **Settings**{.ui}, find **Simulated instruments**{.ui} and choose **On**{.ui}.

Turning the switch on or off reopens the bench, so do it before you set anything up. The setting belongs to the
computer, not to a project. See [Settings](settings.md#settings).

If the bench still says there are no instrument models, plugins are missing. Instrument models come in plugins; the
bench says in which folders NanoApp looks, and **Refresh**{.ui} looks again. See
[A plugin does not appear](problems.md#plugin-problems).

## Add an instrument {#add-instrument}

1. Press **Add instrument**{.ui} (<kbd>Ctrl I</kbd>).
2. The sheet starts searching at once (**Searching…**{.ui}). Each instrument it finds appears under **Found**{.ui} with its
   address. The simulated meters are `SIM::1` and `SIM::2`.
3. Choose one. The sheet fills in **Model**{.ui}, **Address**{.ui} and a **Name**{.ui}, `smu1` for the first source meter.
4. Change the name if you like. Press **Add**{.ui} (<kbd>↵</kbd>).

A new instrument says **Not connected**{.ui} until you choose one of its channels for a role: choosing it connects the
instrument (see [Give roles channels](#roles)).

![The Add instrument sheet, here a second add: SIM::1 is already on the bench and the suggested name is smu2](../assets/pictures/bench-add.png)

An instrument already on the bench is marked **already here**{.ui} and cannot be chosen again. **Search again**{.ui} asks
again.

Not every instrument can be found. For a model that cannot search, such as GPIB and USB instruments, the sheet says so. Use
**By address**{.ui} instead: pick the **Model**{.ui}, type the **Address**{.ui} the way the instrument's own standard writes it (for example
`GPIB0::24::INSTR`), type a **Name**{.ui} and press **Add**{.ui}. A name can use letters, digits, - and _, at most 40, and
two instruments cannot share a name or an address. The simulated source meter answers at `SIM::1` to `SIM::4` only.

An instrument card shows its name, its model, its address, its channels and what it is doing:

| It says | It means |
|---|---|
| **Connecting**{.ui} | NanoApp is opening it. |
| **Connected**{.ui} | It answers. A green dot. |
| **Not connected**{.ui} | It is on the list but not open. |
| **Not reachable**{.ui} | Nothing answers at its address. The reason follows. |
| **Not responding**{.ui} | It was there and stopped answering. |

For the last two, the card has a **Try again**{.ui} button. Press <kbd>↵</kbd> on a card, or the three dots, for its menu:
**Connect**{.ui} or **Disconnect**{.ui}, **Rename…**{.ui}, **Change address…**{.ui} and **Remove from this PC**{.ui}. Removing
deletes no data; runs and files stay where they are, but projects that used the instrument will ask for a channel again. You
cannot change instruments while a run uses them.

## What the channels of an instrument are {#channels}

A source meter has channels that all do the same thing. Other instruments do not. A lock-in amplifier has an output that
makes the reference signal, auxiliary outputs that put out a voltage, and inputs that read one. NanoApp calls what a channel
can do its **kind**, and the instrument's card says it on each row.

![An instrument with channels of several kinds, and the roles that use them](../assets/pictures/bench-lockin-form.png)

Each channel is one row of the card:

- its name, for example `ref`, `aux1` or `in1`;
- its kind, for example **Voltmeter** or **DC source**. A channel can have more than one, and then the row lists
  them, for example "Lock-in · Frequency source";
- a tag with the role that uses the channel, for example **Lock-in** or **Meter**. A channel nobody uses has no tag;
- on the right, what it does now: the readings of a lock-in, a "voltage 31.0 mV" of a meter, the "level 0 V" of an output.

The kinds, and what the rows show, come from the instrument's driver, so a new instrument model brings its own. To write one,
see [A driver](../write/driver.md#channel-kinds).

## Give roles their channels {#roles}

Each card under **Roles · this project**{.ui} is a role. Its subtitle says who needs it, for example **Used by Transfer
curve**. A line above the cards says what to do, for example "Transfer curve needs gate and drain: choose the channel for
each."

For each role:

1. Open the **Channel**{.ui} list: the box under the label **Channel**{.ui} on the role's card. It shows **None**{.ui} while the role
   is empty. It lists every channel of every instrument on the bench, for example `smu1 · channel a · Simulated`.
2. Choose one. NanoApp saves your choice at once. Choose **None**{.ui} to leave the role empty again.

For the example, set `gate` to `smu1 · channel a` and `drain` to `smu1 · channel b`. Two roles cannot share a channel. A channel that another role holds shows that role's name in brackets, and the arrow keys
skip it. For the IV curve, give `smu` the simulated meter's channel `c`, the diode.

You cannot change a role's channel while its output is away from zero volts, or while it is moving. Bring the output to zero
first; see [All outputs to 0 V](#zero).

If a role's instrument is not on this computer any more, or is simulated and you turned simulated instruments off, the card
says so in amber.

### A role that takes several channels {#list-roles}

Some roles take more than one channel, or none. The lock-in sweep has a role **Sources**, a list of DC sources. Its card
says what it holds ("DC source · 1 to 6": at least one, at most six) and who uses it.

![A role with a list of channels: two sources, each with its own limits](../assets/pictures/bench-lists.png)

Under the title, each channel of the list is a row: its place in the list, the channel (`lockin1 · aux1`), its limits in one
line (for example "5 V · 0.1 V · 0.05 s"), what it does now, **Edit limits**{.ui} and a **×**.

- **Add.** The box under the rows says **Add a DC source**. Open it and choose one of the free channels of that kind. When
  the list is full it says so ("Full: at most 6."); when no channel is free it says **No free channel.**{.ui}. If the role needs at
  least one, the card says "At least 1 needed." until it has it.
- **Take off.** The **×** at the end of a row takes the channel out of
  the list. The channel is free again, and the rows below move up.
- **Move.** The order is the order the experiment sees. Press <kbd>Alt ↑</kbd> or <kbd>Alt ↓</kbd> on a row to move it.
- **Limits for each channel.** **Edit limits**{.ui} opens the three safety limits of [that channel](#limits) in the row. A
  channel has its own limits, so a second source can have lower ones than the first. The button reads **Done**{.ui}
  while the fields are open. A channel that is added has no limits yet, so its row opens at once.

As with a single role, none of this can be changed while a run uses the instruments.

A role may also be optional: **None**{.ui} in its **Channel**{.ui} box leaves it empty, and the experiment runs without it.

## Set safety limits {#limits}

A source meter can put out any voltage you ask. Safety limits are the most NanoApp will ask of a channel, whatever an
experiment says. NanoApp refuses an experiment that asks for more. Each role has three, kept for this project:

| Field | Meaning |
|---|---|
| **Maximum voltage**{.ui} | The largest voltage, positive or negative. Nothing beyond it is ever sent. |
| **Largest jump**{.ui} | The largest single change. A bigger change is made in steps of at most this size. It cannot be zero. |
| **Wait between steps**{.ui} | The pause between two steps, in seconds, at most 60. |

Type a number in each field and press <kbd>↵</kbd>, or leave the field. The number is saved. Until all three are set, the card
is tagged **No limits**{.ui} or **Limits incomplete**{.ui}, and every experiment that needs the role says that it has no
limits, or incomplete limits, and does not start. With all three set the tag is **Limits set**{.ui}.

The picture at the top of this page shows an example that works with the simulated source meter and the transfer curve:

| Role | Maximum voltage | Largest jump | Wait between steps |
|---|---|---|---|
| `gate` | 25 | 1 | 0.01 |
| `drain` | 1 | 0.1 | 0.01 |

An experiment that asks for more than a limit ends **Failed**{.ui}, and its error names the limit. The transfer curve
sweeps the gate from -20 V to 20 V by default, so a gate **Maximum voltage**{.ui} below 20 fails it. See
[A run failed](problems.md#stopped).

You cannot set **Maximum voltage**{.ui} below what the channel is at now, and you cannot clear a limit while the channel is
away from zero.

### Work without limits {#no-limits}

If you really want a role with no limits, press **Work without limits…**{.ui} on its card. NanoApp warns you:

> NanoApp will send gate whatever voltage an experiment asks, in one jump.

The dialog has **Cancel**{.ui}, **Set limits**{.ui} (it takes you to the first limit field), and a grey button that counts down
for 10 seconds. When the countdown ends the button turns into **Work without limits**{.ui}; press it to accept. The wait is
there so that you cannot do this by accident.

![The warning about working without limits](../assets/pictures/bench-warning.png)

After that the card is tagged **No limits, accepted**{.ui}, the status line at the bottom says so in amber, and every run you
make in that state is tagged **No limits**{.ui} in the list of runs. The exception ends when you set all three limits, when you
choose another channel for the role, and when you leave the project; next time you must accept it again.

## Read the monitor {#monitor}

The lower part of each role card is a live monitor of its channel.

- **set** is the voltage NanoApp last put on the channel. **measured** is what the instrument reads. Each shows its unit.
  A dash means there is no reading yet.
- The line under them says where the channel is: **live** and the time of the last reading, **not connected**, **going to**
  a target while the channel is moving (with a time estimate), or **set to** a value when the channel is away from zero.
- The header says in one line if the bench is ready, for example "Ready · gate smu1·a, drain smu1·b · limits set". If not, it
  says **Not ready** and why: "gate has no limits", "smu1 not connected", "no channel chosen", and so on.
- The right of the status line at the bottom lists every instrument in use, with a dot: green for connected, amber for
  something to look at, red for a problem. A role away from zero shows there, for example "gate at 2.000 V".

You can also set a channel by hand. Type a voltage in **Set to**{.ui} and press <kbd>↵</kbd> or **Set**{.ui}. NanoApp keeps to the
limits: a value beyond the maximum voltage is refused with **Beyond the safety limit**, and a big change is made in steps. While
the channel moves, **Set**{.ui} becomes **Stop**{.ui} (or press <kbd>Esc</kbd>); the channel goes back to zero. The field
is greyed when the channel cannot be set (no channel chosen, instrument not connected, no limits); point at it to read why.

## A channel that is kept on {#kept}

An experiment can end a source in two ways: **Zero**{.ui}, which brings it back to 0 V, or **Keep on**{.ui}, which leaves it where it
is (see [the form](experiments.md#roles-card)). A kept channel keeps its voltage and its output on, so you can look at the
sample with the field still applied.

The bench says so wherever the channel appears:

- on the instrument's card the row reads **kept on at 0.500 V** in amber, with a **Zero**{.ui} button;
- on the role's card the same, in the row of the channel;
- the line under the title and the status line at the bottom name the channel, for example "Sources 1 at 0.500 V".

**Zero**{.ui} brings that one channel back to 0 V, in steps no bigger than **Largest jump**{.ui}.
**All outputs to 0 V**{.ui} does the same for every channel. Both are greyed during a run.

A kept channel belongs to the next run that picks it: that run starts from the kept value, and its record says so. Any other
run is refused until you zero the channel; the experiment's card says, for example, "Sources 1 kept on at 0.500 V: zero it on
the bench". A queue waits for the same reason. Until then you cannot give the role another channel.

## All outputs to 0 V {#zero}

**All outputs to 0 V**{.ui} (top right of the bench) brings every channel back to zero, in steps no bigger than **Largest jump**{.ui}. The button shows a time estimate while it works. It is greyed when nothing is connected or while a run has the
instruments.

NanoApp also does this for you when you leave a project. If a channel is away from zero, the bench brings it to zero before it
lets go of the instruments, and a sheet says so (**Bringing outputs to zero…**{.ui}). If a channel cannot be made safe, the sheet
says so, and you can **Stay**{.ui} on the bench, **Try again**{.ui}, or **Leave anyway**{.ui}. Leave anyway lets the instruments go
as they are, each with one last try at zero. Do that only after you have looked at the instruments.

A kept channel is not a problem for the bench, but it is for leaving. If you leave the project while a run keeps a channel on,
NanoApp asks first (**Leave now?**{.ui}): it says how many channels are kept on and that leaving brings them to zero. **Stay**{.ui}
keeps the project open and the channel kept on. **Leave**{.ui} brings it to zero, as above, and goes.

![Leaving a project while a channel is kept on](../assets/pictures/leaving-kept.png)

A banner **NOT safe** appears on every section of the project while any channel may still be live. See
[When something goes wrong](problems.md#bench-problems).

Next: [choose an experiment](experiments.md).
