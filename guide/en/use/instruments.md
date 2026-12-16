# The instruments

!!! abstract "At a glance"
    **Instruments** belong to the computer and serve every project; **roles** belong to the project. Each role an
    experiment needs (for example `gate` and `drain`) gets a channel of an instrument and the safety limits for it.
    An experiment starts when all its roles have a connected channel and limits.

```mermaid
flowchart LR
  subgraph PC["This PC · smu1"]
    a["channel a"]:::hw
    b["channel b"]:::hw
    c["channel c"]:::hw
  end
  subgraph PR["This project"]
    g["gate · max 25 V"]:::project
    d["drain · max 1 V"]:::project
  end
  a --> g
  b --> d
  classDef hw fill:#12926a26,stroke:#12926a
  classDef project fill:#2563eb1f,stroke:#2563eb
```

The **Instruments**{.ui} has two parts:

- **Instruments · this PC**: the instruments connected to this computer.
- **Roles · this project**: which channel plays which part in this project, each with its limits. A role is a name an
  experiment uses for something it needs.

Under the title the instruments say what to do next, for example **Next: add an instrument.**; the big button at the top
right runs that step (when it reads **Connect**{.ui}, it connects every instrument). On an empty instruments the steps are
three numbered cards (**Add an instrument**{.ui}, **Choose channels**{.ui}, **Set limits**{.ui}); once there is an
instrument, three buttons, **Instruments**{.ui}, **Roles**{.ui} and **Safety limits**{.ui}, jump to each part and show
a tick when it is done. They disappear when all three are done.

![A set of instruments that is ready](../assets/pictures/instruments.png)

## Try it with simulated instruments {#simulated}

NanoApp ships a **simulated source meter** that answers like a real one. Its channels: `a` and `b` are the gate and
the drain of a made-up transistor, `c` is a diode. Everything it produces is tagged **Simulated**{.ui}.

It is off at first. If the instruments show **No instrument models to choose from**{.ui}, that screen has a
**Show simulated instruments**{.ui} button; otherwise press <kbd>Ctrl ,</kbd> to open **Settings**{.ui} and set **Simulated instruments**{.ui} to **On**{.ui}. The switch belongs to the computer, not to a
project, and reopens the instruments: set it before anything else. See [Settings](settings.md#settings).

If the instruments still lists no models, plugins are missing: it names the folders NanoApp searches, and
**Refresh**{.ui} searches again. See [A plugin does not appear](problems.md#plugin-problems).

## Add an instrument {#add-instrument}

1. Press **Add instrument**{.ui} (<kbd>Ctrl I</kbd>). The sheet searches at once and lists what it finds under
   **Found**{.ui}. The simulated meters are `SIM::1` to `SIM::4`.
2. Choose one. The sheet fills in **Model**{.ui}, **Address**{.ui} and a **Name**{.ui} (`smu1` for the first source
   meter).
3. Edit the name if needed and press **Add**{.ui} (<kbd>↵</kbd>).

![The Add instrument sheet, here a second add: SIM::1 is already on the instruments and the suggested name is smu2](../assets/pictures/instruments-add.png)

A new instrument says **Not connected**{.ui} until it is connected: from its menu (**Connect**{.ui}), or by choosing
one of its channels for a role (see [Give roles their channels](#roles)). The card menu (the three dots, or
<kbd>↵</kbd> on a connected instrument; on one that is not connected, <kbd>↵</kbd> connects it) also has **Disconnect**{.ui}, **Rename…**{.ui}, **Change address…**{.ui} and
**Remove from this PC**{.ui}; removing deletes no data, and projects that used the instrument ask for a channel
again. Nothing can be changed while a run uses the instruments.

??? note "Details: by address, and what an instrument card says"
    A model that cannot search says so ("GPIB and USB instruments cannot be searched: type the address", as is usual
    for GPIB and USB); add the instrument with **By address**{.ui}: pick the **Model**{.ui}, type
    the **Address**{.ui} as the instrument's standard writes it (for example `GPIB0::24::INSTR`), type a **Name**{.ui}
    and press **Add**{.ui}. A name takes letters, digits, - and _, at most 40, and unique on this PC ignoring case. The same address may be used by instruments of different
    models, but not twice by the same model.

    | It says | It means |
    |---|---|
    | "Preparing (first time only) · 0:12" | The plugin's environment is being built. |
    | **Connecting**{.ui} | NanoApp is opening it. |
    | **Connected**{.ui} | It answers (green dot). |
    | **Not connected**{.ui} | Listed, not open. |
    | **Not reachable**{.ui} | NanoApp could not connect it (no answer, or the plugin or driver failed); the reason follows, in a few words (the whole sentence is in the tooltip and at the end of the card's menu). It does not retry by itself. |
    | **Not responding**{.ui} | It was there and stopped answering. |

    The last two add a **Try again**{.ui} button. An instrument already on the instruments is marked
    **already here**{.ui} in the sheet; **Search again**{.ui} repeats the search. When a driver needs software on the
    computer (for example NI-VISA), the card adds a line "Needs NI-VISA: …" with the reason and a link.

## What the channels of an instrument are {#channels}

The channels of a source meter all do the same thing; those of a lock-in amplifier do not (reference output, auxiliary
outputs, inputs). What a channel can do is its **kind**; the kind decides which roles accept it and which limits it
needs.

![An instrument with channels of several kinds, and the roles that use them](../assets/pictures/instruments-lockin-form.png)

If the driver declares kinds, each channel is a row of the card: name, kind (**Voltmeter**, **DC source**), the role that
uses it and what it does now. Without kinds, as in the simulated source meter, channels are small chips (`a`, `b`).
To write kinds see [A driver](../write/driver.md#channel-kinds).

## Give roles their channels {#roles}

Each card under **Roles · this project**{.ui} is a role, with its kind (for example SourceMeter) and who needs it
("Used by Transfer curve"). A card exists for every role that some installed experiment declares.

Choose in the **Channel**{.ui} list of each role; it offers the channels on the instruments that fit the role's kind
(`smu1 · channel a · Simulated`). **None**{.ui} empties the role, and an experiment that treats the role as optional runs
without it.

For the transfer curve: `gate` on `smu1 · channel a`, `drain` on `smu1 · channel b`. The output curve takes the same two roles. A channel serves one role: one taken by another role shows that role's name and the arrow keys
skip it.

The channel of a role cannot change while its output is away from zero or moving; bring it to zero first (see
[All outputs to 0 V](#zero)).

### A role that takes several channels {#list-roles}

Some roles take a list of channels, or none. The lock-in sweep has a role of DC sources, "DC source · 1 to 6" (at
least one, at most six). Each channel in the list has its own limits.

```mermaid
flowchart LR
  subgraph PC["This PC · lockin1"]
    x1["aux1"]:::hw
    x2["aux2"]:::hw
    x3["aux3"]:::hw
  end
  subgraph S["Role · Sources (1 to 6)"]
    m1["1 · aux1 · 5 V"]:::project
    m2["2 · aux2 · 2 V"]:::project
  end
  x1 --> m1
  x2 --> m2
  classDef hw fill:#12926a26,stroke:#12926a
  classDef project fill:#2563eb1f,stroke:#2563eb
```

![A role with a list of channels: two sources, each with its own limits](../assets/pictures/instruments-lists.png)

- **Add** from the box under the rows (**Add a DC source**), which offers the free channels of that kind; **×** takes one off.
- **Move** with <kbd>Alt ↑</kbd> and <kbd>Alt ↓</kbd>. The order is the order the experiment sees.
- **Edit limits**{.ui} opens that channel's [limits](#limits) in the row, so a second source can have lower ones than
  the first.

??? note "Details: list messages"
    A full list says "Full: at most 6."; with no free channel the box says **No free channel.**{.ui}; a role that needs
    some says "At least 1 needed." Each row shows its limits on one line ("5 V · 0.1 V · 0.05 s"). Nothing here changes
    while a run uses the instruments.

## Set the safety limits {#limits}

Limits are the most NanoApp sends to a channel whatever the experiment asks; it refuses an experiment that asks for
more. They are kept per project and **depend on the channel's kind**. A voltage source has three, and a source meter a fourth, the current limit:

| Field | Meaning |
|---|---|
| **Maximum voltage**{.ui} | Largest voltage, positive or negative. |
| **Largest jump**{.ui} | Largest single change, above zero. A bigger change is made in steps of at most this size. |
| **Wait between steps**{.ui} | Pause between two steps, in seconds, at most 60. |
| **Current limit (compliance)**{.ui} | Largest current the source meter lets through, in amperes, either sign. Source meters only. |

A temperature controller has two, in K and K/min: **Max temperature**, the largest set point, and **Max rate**, how fast the set point
is walked towards a far target (see [Set temperature](experiments.md#set-temperature)).

A role that only reads (a meter, a lock-in input) needs none and never blocks an experiment.

Type the values and press **Confirm limits**{.ui}, which sends all fields at once; <kbd>↵</kbd> or leaving a field sends
that field alone, <kbd>Esc</kbd> restores the last accepted value. An empty field (amber dash) is a missing limit: until
all are set the card is tagged **No limits**{.ui} or **Limits incomplete**{.ui} and an experiment that needs the role
does not start. Complete, the tag is **Limits set**{.ui}.

### The current limit {#current-limit}

A source meter keeps its output voltage and lets the current follow, up to the **current limit** (a Keithley's front
panel calls it compliance). Past it the instrument holds the current there and the voltage falls, so a reading sits at
the limit instead of climbing. It is sent to the instrument before the first voltage of every run, which therefore
never starts without one.

Two limits have a default, shown in grey in the empty box and used until you type another value: **Maximum voltage**{.ui}
200 V and **Current limit (compliance)**{.ui} **1 µA**. A device that draws more than 1 µA, a diode or a transistor in
the on state, shows a flat line at 1 µA until the limit is raised. A Keithley refuses a value outside what its model allows
([Keithley](keithley.md#models)).

Values that work with the simulated source meter and the transfer curve: `gate` 25 V, 1 V, 0.01 s; `drain` 1 V,
0.1 V, 0.01 s (maximum, jump, wait).

An experiment that asks for more than a limit ends **Failed**{.ui} and the error names the limit. The transfer curve
sweeps the gate from -20 V to 20 V by default, so a gate **Maximum voltage**{.ui} under 20 fails it. See
[A run failed](problems.md#stopped).

??? note "Details: when a limit is refused"
    **Maximum voltage**{.ui} cannot go below what the channel is at now, and a limit cannot be cleared while the
    channel is away from zero. Limits are locked during a run. A number the field cannot take is not saved, and the
    sentence under the field says what it takes ("A number, please.", "Not below zero.", "At most 60 s."). The other
    sentences:

    | Message | What happened | What to do |
    |---|---|---|
    | Below what the channel is at now (x). | **Maximum voltage**{.ui} is under the present output of the channel. | Bring the channel to zero or lower it first, or type a higher maximum. |
    | Bring outputs to zero first. | A limit is being cleared, a role is changing channel, list channels are being removed or moved, or the instrument is being disconnected, replaced or removed, while the channel is away from zero. | Press **All outputs to 0 V**{.ui}, then repeat the action. |
    | Wait for the channel to arrive. | The channel is still moving (set by hand, **Stop**{.ui} or a zero), a zero is running, or an instrument is connecting. | Wait until it has arrived, then repeat the action. |

### Work without limits {#no-limits}

**Work without limits…**{.ui} on a role's card opens a warning: NanoApp will send the channel whatever voltage an
experiment asks, in one jump. **Cancel**{.ui} and **Set limits**{.ui} go back; a grey button counts down ("Available in
7 s") and then becomes **Work without limits**{.ui}.

The card is then tagged **No limits, accepted**{.ui}, the status line shows it in amber, and every run made this way is
tagged **No limits**{.ui} in the list of runs.

??? note "Details: when the exception ends"
    When all the limits are set, when the role gets another channel, and when the project closes. It must then be
    accepted again.

## Read the monitor {#monitor}

The lower part of a role card monitors its channel: **set** is the last voltage NanoApp put on it, **measured** what
the instrument reads. The header says if the instruments are ready ("Ready · limits set"); if not, **Not ready**{.ui} followed by
every reason, separated by " · " ("Not ready · gate has no limits · smu1 not connected"; "no channel chosen" is another).
The status line at the bottom of the window lists the instruments in use: green connected, amber to look at, red a
problem. It also lists, in amber, roles accepted without limits ("gate: no limits, accepted") and channels away from zero
("gate at 2.000 V"; red if that channel is not safe).

??? note "Details: the header and other reasons for Not ready"
    A channel away from zero comes first ("Ready · gate at 2.000 V · limits set"), a channel kept on is counted
    ("Ready · 1 channel kept on · limits set"), and accepted roles read "no limits, accepted" or "gate without limits".
    The line under **set** and **measured** says **live**, **not connected**, **going to** a target or **set to** a
    value. Other reasons: "paused for a run", "a run goes", "bringing outputs to zero", "gate is not at zero", "2 instruments not reachable", "Sources needs at least 1".

A channel can also be set by hand: type a voltage in **Set to**{.ui} and press <kbd>↵</kbd> or **Set**{.ui}. The limits
hold: a value above the maximum is refused (**Beyond the safety limit**), and a big change is made in steps. While the
channel moves, **Stop**{.ui} (or <kbd>Esc</kbd>, with the focus in that channel's card) sends it back to zero; it is
refused while a zero is running.

## A channel kept on {#kept}

An experiment ends a source in one of two ways: **Zero**{.ui}, back to 0 V, or **Keep on**{.ui}, which leaves it where it
is with its output on (see [the form](experiments.md#roles-card)), to look at the sample under the applied field. This holds when the run finishes or is stopped; a run that fails tries to
bring every channel to zero, kept ones included.

The channel's row reads **kept on at 0.500 V** in amber. Rows of channels of instruments that declare kinds, and rows of
list roles, also have a **Zero**{.ui} button that brings it to 0 V in steps of at most **Largest jump**{.ui} (greyed
during a run and while a zero is running); channels that can only be kept on have none. On a role card, and for channels
of meters without kinds such as the simulated one, the monitor line only says "kept on at 0.500 V": use
[All outputs to 0 V](#zero).

A channel kept on belongs to the next run that picks it, which starts from the value it was left at (the record says so). Any other
run is refused ("Sources 1 kept on at 0.500 V: zero it on the instruments"), and so is a queue, until the channel is zeroed. The
role cannot change channel meanwhile.

## All outputs to 0 V {#zero}

**All outputs to 0 V**{.ui} (top right) brings every channel that can be zeroed back to zero, in steps of at most
**Largest jump**{.ui}, with a time estimate. A channel that can only be kept on, like a lock-in reference, is skipped.

Leaving a project does the same (**Bringing outputs to zero…**{.ui}). If a channel cannot be made safe, the sheet "Some
outputs are not at zero" offers **Stay**{.ui}, **Try again**{.ui} and **Leave anyway**{.ui}, which releases the
instruments as they are after one last try at zero. Look at the instruments first. Leaving also asks first (**Leave now?**{.ui}) when a run goes, when the queue is on or has
entries waiting, when a plugin job runs, or when a channel is kept on. With only channels kept on, **Leave**{.ui} zeroes
them and goes; the button reads **Stop and leave**{.ui} while a run goes and **Quit anyway**{.ui} for a plugin job.

![Leaving a project while a channel is kept on](../assets/pictures/leaving-kept.png)

While a channel may still be live, a **NOT safe** banner appears on every section of the project. See
[When something goes wrong](problems.md#instruments-problems).

Next: [choose an experiment](experiments.md).
