# The instruments

!!! abstract "At a glance"
    **Instruments** is step 1 of NanoApp: the devices on this computer, with the channels each one has. Every instrument
    connects by itself when the app opens. On each channel you write what it is **wired to** ("back gate") and set its safety
    limits, once. An experiment then offers the channels by that word and shows their limits (see [Connections](experiments.md#connections)).


```mermaid
flowchart LR
  subgraph PC["This PC · smu1"]
    a["channel a · wired to back gate · max 25 V"]:::hw
    b["channel b · wired to drain contact · max 1 V"]:::hw
    c["channel c"]:::hw
  end
  subgraph EX["Experiment · Transfer curve · Connections"]
    g["gate"]:::project
    d["drain"]:::project
  end
  a --> g
  b --> d
  classDef hw fill:#12926a26,stroke:#12926a
  classDef project fill:#2563eb1f,stroke:#2563eb
```

Instruments belong to the computer and serve every user and project. Nothing here depends on an experiment: installing
an experiment adds nothing to this page.

## The page {#page}

The title line holds the page title, the state (**Ready**{.ui}, or **Not ready**{.ui} followed by every reason, separated
by " · ") and three buttons: **All outputs to 0 V**{.ui} ([below](#zero)), **Go to experiments**{.ui} (the white one,
step 2) and **Add instrument**{.ui} (<kbd>Ctrl I</kbd>). Under the title, a line says what to do next, for example **Next: add an instrument.**

Below comes one section, **Instruments**{.ui}, with a line that counts ("Instruments · 2 connected · 3 channels"), a
reminder of what **Wired to**{.ui} is, and **one full-width card per instrument**. A card shows the instrument's name,
model and address, what it is doing now ([the states](#states)), and a row for each of its channels. The rows are there
whether the instrument is connected or not, because the driver declares its channels.

![The instruments page: one card per instrument, each channel with its Wired to word and its limits](../assets/pictures/instruments.png)

??? note "Details: what a channel row holds"
    A row starts with the channel's name (`a`, `b`) and what it can do (its **kind**, such as DC source or voltmeter). On a connected
    instrument its live reading closes the row ("now 0.000 V"). Under it come the **Wired to**{.ui} box and the
    limits; both are always editable, except while a run uses the instrument (the card then says **In a run**). The state
    line at the top reads "Opening the instruments…" until every card has tried to connect.

## Try it with simulated instruments {#simulated}

NanoApp ships a **simulated source meter** that answers like a real one. It has one address, `SIM::1`, so it can be added once.
Its channels: `a` and `b` are the gate and the drain of a made-up transistor, `c` is a diode. A **simulated lock-in** plays the
[SR830 and the 34401A](#sr830) at `SIM830::1` and `SIM830::2`. Everything they produce is tagged **Simulated**{.ui}.

It is off at first. If the page shows **No instrument models to choose from**{.ui}, that screen has a **Show simulated instruments**{.ui}
button; otherwise press <kbd>Ctrl ,</kbd> to open **Settings**{.ui} and set **Simulated instruments**{.ui} to **On**{.ui}. The switch belongs to the
computer, not to a project, and it reopens the instruments: set it before anything else. See [Settings](settings.md#settings).

If the page still lists no models, plugins are missing: it names the folders NanoApp searches, and **Refresh**{.ui} searches
again. See [A plugin does not appear](problems.md#plugin-problems).

## Add an instrument {#add-instrument}

With no instrument yet, the page shows an empty card, **No instrument yet**{.ui}, that says what an instrument is and has two
buttons: **Add instrument**{.ui} and **Find instruments**{.ui}.

1. Press **Add instrument**{.ui} (<kbd>Ctrl I</kbd>). The sheet searches at once and lists under **Found**{.ui} only what the
   drivers found, not every model installed. The simulated meter is `SIM::1`. With nothing found it says **No instruments found**{.ui};
   add the instrument **By address**{.ui} (Details below).
2. Choose one. The sheet fills in **Model**{.ui}, **Address**{.ui} and **Name**{.ui} (`smu1` for the first source
   meter).
3. Edit the name if you need to and press **Add**{.ui} (<kbd>↵</kbd>).

![The Add instrument sheet, second add: SIM::1 already on the page and the suggested name smu2](../assets/pictures/instruments-add.png)

The new instrument starts connecting at once. The card menu (the three dots, or the <kbd>Menu</kbd> key) also has **Connect**{.ui} or
**Disconnect**{.ui}, **Rename…**{.ui}, **Change address…**{.ui} and **Remove from this PC**{.ui}. Removing deletes no data; the
experiments that used the instrument ask for a channel again. Nothing can be changed while a run uses the instruments.

??? note "Details: the address, and what a search cannot do"
    A model that cannot search says so ("GPIB and USB instruments cannot be searched: type the address", as is usual
    for GPIB and USB); add the instrument **By address**{.ui}: pick the **Model**{.ui}, type the
    **Address**{.ui} as the instrument's standard writes it (for example `GPIB0::24::INSTR`), type a **Name**{.ui}
    and press **Add**{.ui}. A name takes letters, digits, - and _, at most 40, and is unique on the PC ignoring case. The same
    address may be used by instruments of different models, but not twice by the same model.
    Only one of them connects at a time: an instrument listed under two names, or open in another NanoApp, is refused the
    second time. NanoApp cannot hold back other programs (LabVIEW, VISA consoles), another PC, another user account, or a
    second spelling of the address (`GPIB0::24` and `GPIB0::24::INSTR`).

    An instrument already on the page is marked **already here**{.ui} in the sheet; **Search again**{.ui} repeats the search.
    **Search details**{.ui}, once the search is over, opens **What each driver found**{.ui}: every driver with its answer, either the
    addresses it found, **Nothing found**{.ui}, **Not searched**{.ui} (for GPIB and USB, with the advice to type the address), or
    **Could not search**{.ui} with the reason. Under the list, a line "2 drivers could not search" points there when a search failed.
    ![The Search details dialog: each driver with what it found](../assets/pictures/search-details.png)

    When a driver needs software on the computer (for example NI-VISA), the card adds a line, "Needs NI-VISA: …", with the reason and a link.

## The SR830 and the 34401A {#sr830}

The **SR830** lock-in amplifier is one instrument with many channels, named as on its panel: `ref` (the lock-in and its
reference frequency), `sine` (SINE OUT), `aux1` to `aux4` (the AUX OUTs) and `in1` to `in4` (the AUX INs). The kind of each says
what it does: **Lock-in** and **Frequency source**, **Sine output**, **DC source**, **Voltmeter**. The
**HP / Agilent 34401A** multimeter has one channel, `in`, a **Multimeter**. Both talk over GPIB (as the
[Keithley](keithley.md#connect) does): the search lists GPIB instruments that answer as an SR830 or a 34401A, and the
address can also be typed.

Connecting only asks who it is, and refuses an instrument that is not one. Like the Keithleys they are never reset, and a
channel left alone is never touched. Which channel does what in a run is for the experiment: see
[The lock-in measurement](lockin.md).

The limits follow the kind. The lock-in has **Largest frequency**; SINE OUT has **Largest jump**{.ui} and **Wait between steps**{.ui} (2 mV and 0.1 s at first); an AUX OUT has **Largest level** besides, and the same two (1 mV and 0.1 s at first). SINE OUT has no zero: its
smallest amplitude is 4 mV.

![The simulated lock-in and 34401A on the Instruments page, each channel with its kind and limits](../assets/pictures/instruments-lockin.png)

## Connecting, and what a card says {#states}

Every instrument connects by itself when the app opens, and the card shows the busy logo while it does. Connecting only
opens the link and asks the instrument who it is: drivers never reset an instrument or switch an output on, so
connecting on load changes nothing on your lab table. You can edit labels and limits at any moment, connected or not.

| The card says | It means | What you can do |
|---|---|---|
| "Preparing (first time only) · 0:12" | The plugin's environment is being built. | Wait; edit the channels. |
| **Connecting…**{.ui} | NanoApp is opening the link. | Edit; **Cancel**{.ui}. |
| **Connected**{.ui} | It answers: model and address show, and each channel's reading. | Everything. |
| **Not reachable**{.ui}, with the reason in words ("No answer at GPIB0::24") | NanoApp could not connect (no answer, or the plugin or driver failed). | **Connect again**{.ui}; or **Change address…**{.ui} in the menu. |
| **Not responding**{.ui}, with the reason | It was connected and stopped answering. | **Connect again**{.ui}. |
| **Not connected**{.ui} | Listed, and you disconnected it. | **Connect**{.ui}. |

NanoApp does not retry a failure by itself: fix the cause (cable, power, address), then press **Connect again**{.ui}. The whole sentence of the
reason is one step away: rest the pointer on the line, or open the card's menu. See
[An instrument does not answer](problems.md#instruments-instruments).

## Refresh the instruments {#refresh}

**Refresh**{.ui}, beside the line that says whether the instruments are ready, closes the instruments and opens them again, and
lists the drivers installed since they were opened. A driver installed meanwhile also offers **Refresh**{.ui} on its plugin's
row in **Settings**{.ui}, **Plugins**{.ui}. Refresh reads no plugin's code again: after you edit a driver, close NanoApp and
open it again.

It first brings every output to 0 V. If a run kept a channel on, it asks first (**Refresh the instruments now?**{.ui}, with
**Cancel**{.ui} and **Refresh**{.ui}). If an output cannot be brought to zero, the instruments stay
open and nothing is reconnected: choose **Try again**{.ui}; or **Cancel**{.ui}, connect the lost instrument again, bring its
output to zero and refresh.

Refresh is refused while a run goes, and while runs wait in the queue, since closing the instruments would lose them: run them
or clear the queue first. Turning simulated instruments on or off reopens the instruments too, and is refused the same way.
With runs waiting, the message offers **Open the queue**{.ui}.

## Give the channels a word and limits {#wired-to}

Each channel row has a box **Wired to**{.ui}: your own word for what the channel is connected to, typed once ("back gate",
"top contact 3"). Leave it empty and the channel's own name stands for it. The word is a combo box: type, or pick a suggestion (the
names experiments use for their channels, such as `gate` or `drain`, and the words you used before). Press <kbd>↵</kbd>, pick one
or leave the box to keep it.

Experiments offer channels by this word, among the channels of the right kind. A channel whose word matches the name of an
experiment's connection (case aside) is chosen for it the first time, so the usual set-up connects itself.

![An instrument with channels of several kinds, each with its word and limits](../assets/pictures/instruments-lockin-form.png)

??? note "Details: kinds of channel"
    The channels of a source meter all do the same thing; those of a lock-in amplifier do not (reference output, auxiliary
    outputs, inputs). What a channel can do is its **kind**; the kind decides which experiments can use it and which limits it
    needs. When a driver declares kinds, each channel row names them (**Voltmeter**, **DC source**); without kinds, as in the
    simulated source meter, the row shows only the name. To write kinds see [A driver](../write/driver.md#channel-kinds).

## Set a channel by hand {#set-by-hand}

Every channel that can be set (a source meter, a voltage source) has **Set to**{.ui} under its fields: type a value and press
**Set**{.ui} or <kbd>↵</kbd>. The channel goes there under its own limits, by its largest jump and its wait between steps; the row
says "going to 1 V · about 4 s" and **Set**{.ui} becomes **Stop**{.ui}, which brings the channel back to zero (a
temperature or a frequency has no zero to go to: it stays where it had got). A value the
limits refuse (beyond the maximum voltage, not a number) is said in words under the field and nothing moves; <kbd>Esc</kbd>
brings back the previous text and clears the words. The controls are off while a run uses the instruments and while the
instrument is not connected; rest the pointer on them for the reason. A channel that only reads has none.

## Set the safety limits {#limits}

NanoApp sends a channel at most what its limits allow, whatever the experiment asks, and refuses an experiment that asks
for more. The limits belong to the channel, because they protect what is wired to it, and **they depend on the channel's kind**.
A voltage source has three; a source meter has two more, the current limit and the largest direct edge:

| Field | Meaning |
|---|---|
| **Maximum voltage**{.ui} | Largest voltage, positive or negative. |
| **Largest jump**{.ui} | Largest single change, above zero. A bigger change is made in steps of at most this size. |
| **Wait between steps**{.ui} | Pause between two steps, in seconds, at most 60. A longer one, written in the file by hand, is not used: outputs still go down, at the last good delay or the driver's own (60 s if it has none), and a delay you type then counts from the next step. |
| **Current limit (compliance)**{.ui} | Largest current the source meter lets through, in amperes, either sign. Source meters only. |
| **Largest direct edge** | Largest change a run may make in one command, as a pulse edge does. Source meters only. Empty at first: the channel then allows no direct edge, and the field says "No direct edges on this channel". An empty field never stops an experiment that does not use direct edges. |

A temperature controller has two, in K and K/min: **Maximum temperature**{.ui}, the largest set point, and **Maximum rate**{.ui}, how fast the set point is
walked towards a far target (see [A series over temperature](run.md#series-temperature)).

The largest direct edge cannot be above the **Maximum voltage**{.ui}: "At most 60 V, the channel's largest voltage". The maximum voltage cannot be below it: "At least 5 V, the largest direct edge". Experiments that send a pulse ([Pulses](pulses.md#edges)) read it.

A channel that only reads (a meter, a lock-in input) needs none and never blocks an experiment.

Small numbers read with SI prefixes: a current limit shows as **1 µA**, never 0.000001 A. You can type them the same way:
`1 µA`, `1u`, `5 mV` or `10 ms` (a number, an optional prefix and the field's own unit; a unit that is not the field's is refused).
A number alone takes the unit shown in the box: in a box that shows µA, `10 mA` needs its unit.

Type the values and press **Confirm limits**{.ui}, which sends all the fields of that channel at once; <kbd>↵</kbd> or leaving a field sends
that field alone, and <kbd>Esc</kbd> restores the last accepted value. An empty field (an amber dash) is a missing limit: an experiment
that uses the channel does not start until all are set, or until you accept working without limits ([below](#no-limits)).

### The current limit {#current-limit}

A source meter keeps its output voltage and lets the current follow, up to the **current limit** (a Keithley's front
panel calls it compliance). Past it the instrument holds the current and the voltage falls, so the reading sits at the
limit instead of climbing. It is sent to the instrument before the first voltage of every run, so a run
never starts without one.

Two limits have defaults, shown in grey in the empty box and used until you type a value: **Maximum voltage**{.ui} is
200 V and **Current limit (compliance)**{.ui} is **1 µA**. A device that draws more than 1 µA, such as a diode or a transistor in the
on state, shows a flat line at 1 µA until the limit is raised. A Keithley refuses a value outside what its model allows
([Keithley](keithley.md#models)).

Values that work with the simulated source meter and the transfer curve: `gate` 25 V, 1 V, 0.01 s; `drain` 1 V,
0.1 V, 0.01 s (maximum, jump, wait).

An experiment that asks for more than a limit ends **Failed**{.ui} and the error names the limit. The transfer curve
sweeps the gate from -20 V to 20 V by default, so a gate **Maximum voltage**{.ui} under 20 fails it. See
[A run failed](problems.md#stopped).

??? note "Details: when a limit is refused"
    **Maximum voltage**{.ui} cannot go below what the channel is at now, and a limit cannot be cleared while the
    channel is away from zero. Limits are locked during a run. A number field cannot take what is not a number, and the
    sentence under the field says what it takes ("A number, please.", "Not below zero.", "At most 60 s."). The other
    sentences:

    | Message | What happened | What to do |
    |---|---|---|
    | Below what the channel is at now (x). | **Maximum voltage**{.ui} under the present output of the channel. | Bring the channel to zero or lower it first, or type a higher maximum. |
    | Bring outputs to zero first. | A limit is being cleared, or the instrument is being disconnected, replaced or removed, while a channel is away from zero. For the last three, also while a SINE OUT set by hand is above 4 mV. | Press **All outputs to 0 V**{.ui}, then repeat the action. |
    | Wait for the channel to arrive. | The channel is still moving (a zero is running), or the instrument is connecting. | Wait until it has arrived, then repeat the action. |

### Work without limits {#no-limits}

A channel with no limits makes an experiment refuse to start. On the experiment's page, the channel's line in **Connections**
says so and offers **Work without limits…**{.ui}: a warning that NanoApp will send the channel whatever voltage the
experiment asks, in one jump. **Cancel**{.ui} goes back; a grey button counts down ("Available in
7 s") and then becomes **Work without limits**{.ui}.

The channel then reads "Working without limits.", the status line shows it in amber ("gate: no limits, accepted"), and every run made this way is
tagged **No limits**{.ui} in the list of runs.

??? note "Details: when the exception ends"
    The exception ends when all the limits are set, and when the project closes. It must then be accepted again.

## A channel kept on {#kept}

A run normally ends with every source back at 0 V. An experiment can also be written to **Keep on**{.ui} a source, which leaves it
where it is with its output on (see [Roles and their settings](../write/roles.md#at-end)), for example to look at a sample under an applied field. It
holds when the run finishes or is stopped; a failed run tries to bring every channel to zero, kept ones included.

The channel's row reads **kept on at 0.500 V** in amber, with a **Zero**{.ui} button that brings it to 0 V in steps of at most **Largest jump**{.ui} (greyed
during a run and while a zero is running). A channel that can only be kept on has none.

A channel kept on belongs to the next run that picks it, which starts from the value it was left at (the record says so). Any other
run is refused ("Sources 1 kept on at 0.500 V: zero it on the instruments"), and so is the queue, until the channel is zeroed.

## All outputs to 0 V {#zero}

**All outputs to 0 V**{.ui} (in the title line) brings every channel that can be zeroed back to zero, in steps of at most
**Largest jump**{.ui}, with a time estimate. A channel that can only be kept on, like a lock-in reference, is skipped. SINE OUT cannot be 0: set by hand, it goes down to 4 mV, here and on leaving the
project, also after you have left the page you set it from. One a run kept on stays [kept on](#kept) once you leave that
experiment's page.
The queue is put on hold: no waiting run drives the outputs again until you press **Continue**{.ui}.

An instrument still connecting is included: the button reads "Waiting for smu1 to connect", and its outputs go to
zero as soon as it connects. Leaving the project waits for it in the same way; **Leave anyway**{.ui} is offered at once, and
leaves its outputs as they are.

Do not touch an instrument while a run goes: the app may not notice. A higher current limit on an output held at its
limit lets the voltage rise. To switch an output off by hand, bring it to zero in the app first, then use the panel.

Leaving the project does the same (**Bringing outputs to zero…**{.ui}). If a channel cannot be made safe, the sheet "Some
outputs are not at zero" offers **Stay**{.ui}, **Try again**{.ui} and **Leave anyway**{.ui}, which releases the
instruments after one last try at zero. Look at the instruments first. Leaving also asks first (**Leave now?**{.ui}) when a run goes, the queue is on or has
entries waiting, when a plugin job runs, or when a channel is kept on. With only channels kept on, **Leave**{.ui} zeroes
them and goes; the button reads **Stop and leave**{.ui} while a run goes and **Quit anyway**{.ui} for a plugin job.

![Leaving a project while a channel is kept on](../assets/pictures/leaving-kept.png)

While a channel may still be live, a **NOT safe** banner appears on every section of the project. See
[When something goes wrong](problems.md#instruments-problems).

Next: [choose an experiment](experiments.md).
