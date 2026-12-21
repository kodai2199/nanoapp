pragma Singleton
import QtQuick
import NanoApp.Bridge

// The words of the instruments: what the Instruments bridge says in codes, as sentences people read.
QtObject {
    // A limit field that outlives its limit for a moment (the role changed, or the card is going away) reads blank.
    // A channel row outlives its channel for a moment (the instrument went), reads blank.
    readonly property var blankChannel: ({ name: "", kinds: [], wiredTo: "", limits: [], switches: [], settable: false, setUnit: "", setText: "", setError: ({}), cannotSet: ({}) })
    readonly property var blankInstrument: ({ name: "", driverName: "", identity: "", reason: ({}), since: 0, simulated: false, address: "", status: "idle", state: "", needs: [], problem: ({}), channels: [], channelKinds: [], limits: ({}), wiredTo: ({}) })
    readonly property var blankLimit: ({ name: "", label: "", unit: "", text: "", defaultText: "", error: ({}), hint: ({}), good: "", fromFile: false })

    // What a channel the instruments hold is called: the label it is wired to, else "smu1 · a".
    function heldName(entry) {
        return entry.label !== "" ? entry.label : channelName(entry.channel)
    }

    // The label a channel is wired to ("" when none).
    function wiredLabel(channel) {
        for (const item of Instruments.instruments) {
            for (const one of item.channelKinds ?? []) {
                if (item.name + ":" + one.name === channel)
                    return one.wiredTo
            }
        }
        return ""
    }

    // A role in a person's words, from the instruments' entry (`label`, `index`): "Gate", or for the place of a
    // list role "Sources 2" (counted from 1). Never the binding name ("sources[1]").
    function roleName(entry) {
        const label = entry.label || entry.role || entry.name
        return (entry.index ?? -1) >= 0 ? qsTr("%1 %2").arg(label).arg(entry.index + 1) : label
    }

    // The same from a binding name and the instruments' `roles` (a name the instruments do not list: its base and place).
    function roleNameOf(roles, name) {
        const entry = (roles ?? []).find(item => item.name === name)
        if (entry)
            return roleName(entry)
        // a role the instruments no longer lists ("sources[1]"): its place from 1, never the brackets.
        const place = /^(.+)\[(\d+)\]$/.exec(String(name))
        return place ? qsTr("%1 %2").arg(place[1].charAt(0).toUpperCase() + place[1].slice(1)).arg(Number(place[2]) + 1) : name
    }

    // "kept on at 0.50 V": what a run left a channel at.
    function keptText(kept) {
        return qsTr("kept on at %1").arg(kept.unit !== "" ? kept.value + " " + kept.unit : kept.value)
    }

    // "Lock-in · Frequency source": the kinds one channel plays, as the driver words them.
    function kindsText(channel) {
        return channel.kinds.map(item => item.label).join(" · ")
    }

    // "x 1.20 mV · y 0.30 mV": a channel's readings in a row.
    function readingsRow(readings, rich) {
        return readings.filter(item => item.value !== "–")
            .map(item => readingSi(item, rich)).join(" · ")
    }

    // A reading in the SI form the channel rows use: "x 1.20 mV" (the quantity first, as the driver names it).
    function readingSi(item, rich) {
        return rich ? qsTr("%1 %2").arg(escaped(fieldName(item))).arg(amountRich(item.value, item.unit))
                    : qsTr("%1 %2").arg(fieldName(item)).arg(Format.amount(item.value, item.unit))
    }

    // How many kept channels the status line counts that its voltages do not already say.
    function keptCount(held) {
        return held.filter(entry => !!entry.kept && !entry.away && !entry.keepOnly).length
    }

    // A limit's value as shown: a current with an SI prefix ("1 µA"), the rest as written.
    function limitValue(item, text) {
        if (item.unit === "A")
            return Format.quantity(text, item.unit)
        return item.unit !== "" ? text + " " + item.unit : text
    }

    // What a limit is shown with: its own value, else its kind's default; "" for neither.
    function limitShown(item) {
        const text = item.text !== "" ? item.text : (item.defaultText ?? "")
        return text !== "" ? limitValue(item, text) : ""
    }

    // Beside the address field: an address as the instrument's own standard writes it.
    readonly property string addressExample: "GPIB0::24::INSTR" // lint-ok: an address format, not shown as words

    // What a reading is, in a word: the value the channel is set to, or what it measures.
    function readingLabel(reading, index) {
        const set = reading ? reading.set : index === 0
        return set ? qsTr("set") : qsTr("measured")
    }

    // A role's readings on one line: "set 0.000 V · measured 1.24 pA" (the same words as the instruments' cards).
    // `rich`: the same line as StyledText, each number in bold (labels, units and dots stay regular).
    function readingsLine(readings, rich) {
        return readings.map((item, index) => qsTr("%1 %2").arg(rich ? escaped(readingLabel(item, index)) : readingLabel(item, index))
                            .arg(rich ? amountRich(item.value, item.unit) : Format.amount(item.value, item.unit))).join(" · ")
    }

    // Text as StyledText takes it: no tag in it is read as one.
    function escaped(text) {
        return String(text).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;")
    }

    // "<b>1.24</b> pA": the amount with its number in bold; no value (a dash) stays plain.
    function amountRich(value, unit) {
        const number = Format.amount(value, "")
        return number === "–" ? number : "<b>" + escaped(number) + "</b>" + (unit !== "" ? " " + escaped(unit) : "") // lint-ok: StyledText tags, not shown words
    }

    // What "All outputs to 0 V" does with a channel that only keeps and cannot be 0 (the SINE OUT):
    // "SINE OUT goes to 4 mV, its smallest: it cannot be 0"; "" when no channel has such a floor.
    function zeroFloorText(held) {
        return held.filter(entry => entry.zeroFloor.unit !== undefined)
            .map(entry => qsTr("%1 goes to %2 %3, its smallest: it cannot be 0").arg(heldName(entry)).arg(entry.zeroFloor.value).arg(entry.zeroFloor.unit)).join("; ")
    }

    // Why "All outputs to 0 V" is off.
    function zeroReason(inRun) {
        return inRun ? qsTr("In a run") : qsTr("No instrument connected")
    }

    // The long form of a limit's label: the field's accessible description (the label itself is short, so it never elides).
    function limitDescription(name) {
        return name === "step_delay" ? qsTr("Delay between steps") : ""
    }

    // A reading's or limit's name in words: the kind's own label when it gives one.
    function fieldName(item) {
        return item.label || item.name
    }
    // `label`: the label the kind gives the limit (the instruments' `label`), else our words, else the name.
    function limitLabel(name, label) {
        if (label)
            return label
        switch (name) {
        case "max_voltage":
            return qsTr("Maximum voltage")
        case "current_limit":
            return qsTr("Current limit (compliance)")
        case "max_step":
            return qsTr("Largest jump")
        case "step_delay":
            return qsTr("Wait between steps")
        case "max_temperature":
            return qsTr("Maximum temperature")
        case "max_rate":
            return qsTr("Maximum rate")
        default:
            // a limit the author gave no label: its name as words ("max_frequency" -> "Max frequency")
            return name.length > 0 ? (name.charAt(0).toUpperCase() + name.slice(1)).split("_").join(" ") : name
        }
    }

    // "Maximum voltage 10 V · Largest jump 0.5 V": a role's limits (`{name, text, unit}` each), as the instruments and the
    // instruments cards word them; a limit with no value is left out.
    function limitsLine(items) {
        return items.filter(item => limitShown(item) !== "")
            .map(item => qsTr("%1 %2").arg(limitLabel(item.name, item.label)).arg(limitShown(item))).join(" · ")
    }

    // The tag a locked card wears in its header (the instruments are on loan to a run); "" when not.
    function inRunTag(locked) {
        return locked ? qsTr("In a run") : ""
    }
    // First word of the header's status line: the instruments are ready, or a run has the instruments.
    function readyWord(inRun) {
        return inRun ? qsTr("In a run") : qsTr("Ready")
    }
    // "smu1·a": the channel as the header says it.
    function channelName(value) {
        return value.split(":").join(" · ")
    }

    // "2 connected · 4 channels", or "1 of 2 connected · 4 channels" when not all are: the Instruments header and
    // the Overview card say it alike.
    function counts(instruments) {
        const connected = instruments.filter(item => item.state === "connected").length
        const channels = instruments.reduce((sum, item) => sum + (item.channelKinds ?? []).length, 0)
        const head = connected === instruments.length ? qsTr("%n connected", "", connected) : qsTr("%1 of %n connected", "", instruments.length).arg(connected)
        return head + " · " + qsTr("%n channel(s)", "", channels)
    }

    // The line under the instruments' title: what to do next (the bridge's `todo`: a code and the name it is about).
    function nextText(todo, roles) {
        switch (todo.code) {
        case "add-instrument":
            return qsTr("Next: add an instrument.")
        case "connect":
            return qsTr("Next: connect %1.").arg(todo.name)
        case "choose-channel":
            return todo.name !== "" ? qsTr("Next: choose the channel for %1.").arg(roleNameOf(roles, todo.name)) : qsTr("Next: choose a channel for each role.")
        case "set-limits":
            return qsTr("Next: set the safety limits for %1.").arg(roleNameOf(roles, todo.name))
        case "experiments":
            return qsTr("Instruments ready. Next: choose an experiment.")
        }
        return ""
    }

    // The header's main button: the verb of the same step.
    function nextVerb(code) {
        switch (code) {
        case "add-instrument":
            return qsTr("Add instrument")
        case "connect":
            return qsTr("Connect")
        case "choose-channel":
            return qsTr("Choose channel")
        case "set-limits":
            return qsTr("Set limits")
        }
        return qsTr("Choose experiment")
    }

    // The checklist: a step's title and the name of its button.
    function stepTitle(step) {
        switch (step) {
        case "instruments":
            return qsTr("Instruments")
        case "channels":
            return qsTr("Channels")
        }
        return qsTr("Safety limits")
    }

    // `now` is the bridge's clock (`Instruments.now()`), the same one `item.since` was read from.
    // The card's line: the reason in a few words, so that it fits the card's two lines.
    function instrumentStatus(item, now) {
        return statusOf(item, now, true)
    }

    // The card's state: a failure says only that it failed ("Not reachable"); why is `instrumentReason`.
    function instrumentState(item, now) {
        if (!Messages.has(item.problem) && item.state === "not reachable")
            return qsTr("Not reachable")
        if (!Messages.has(item.problem) && item.state === "not responding")
            return qsTr("Not responding")
        return statusOf(item, now, true)
    }

    // The reason a connect failed, in words, on a line of its own ("" when it did not fail or none is known).
    function instrumentReason(item) {
        const failed = item.state === "not reachable" || item.state === "not responding"
        return failed && !Messages.has(item.problem) && Messages.has(item.reason) ? Messages.said(item.reason) : ""
    }

    // The next step on the card: stop a connect in progress, try a failed one again, or connect
    // one left not connected; none while connected, or when the driver itself is missing.
    function instrumentAction(item) {
        if (Messages.has(item.problem))
            return ""
        switch (item.state) {
        case "connecting":
        case "preparing":
            return qsTr("Cancel")
        case "not reachable":
        case "not responding":
            return qsTr("Connect again")
        case "not connected":
            return qsTr("Connect")
        }
        return ""
    }

    // The whole sentence of the same line (the card's tooltip and the instrument's menu).
    function instrumentStatusFull(item, now) {
        return statusOf(item, now, false)
    }

    // The whole line of the reason or problem behind an instrument's state, else "" (nothing more to say).
    function instrumentWhy(item) {
        return Messages.has(item.problem) || Messages.has(item.reason) ? statusOf(item, 0, false) : ""
    }

    function statusOf(item, now, short) {
        const said = short ? Messages.saidShort : Messages.said
        if (Messages.has(item.problem))
            return said(item.problem)
        switch (item.state) {
        case "preparing":
            return qsTr("Preparing (first time only) · %1").arg(Format.elapsed(now - item.since))
        case "connecting":
            return qsTr("Connecting…")
        case "connected":
            return qsTr("Connected")
        case "not reachable":
            return Messages.has(item.reason) ? qsTr("Not reachable: %1").arg(said(item.reason)) : qsTr("Not reachable")
        case "not responding":
            return Messages.has(item.reason) ? qsTr("Not responding: %1").arg(said(item.reason)) : qsTr("Not responding")
        default:
            return qsTr("Not connected")
        }
    }

    // "now 0.000 V": what a channel reads now (`readings` is `Instruments.readings[channel]`: the set quantity
    // first), "" when it reads nothing (not connected, or no value).
    function nowText(readings) {
        const found = (readings ?? []).find(item => item.set && item.value !== "–") ?? (readings ?? []).find(item => item.value !== "–")
        return found ? qsTr("now %1").arg(found.unit !== "" ? found.value + " " + found.unit : found.value) : ""
    }

    // What a driver needs, in the plugin's own words and link: "Needs NI-VISA: the vendor driver https://...".
    function needsText(needs) {
        return needs.filter(need => need.name !== "" || need.why !== "" || need.url !== "")
            .map(need => qsTr("Needs %1").arg([need.name + (need.why !== "" ? ": " + need.why : ""), need.url]
                .filter(part => part !== "").join(" "))).join("; ")
    }

    function instrumentDescription(item) {
        return item.identity !== "" ? item.identity : item.driverName
    }

    function isBad(item) {
        return item.status === "bad"
    }

    function waitingTexts(waiting, instruments) {
        const lost = []
        const silent = []
        const parts = []
        for (const reason of waiting) {
            const found = instruments.find(item => item.name === reason.facts.instrument)
            if (reason.code === "not-connected" && found && isBad(found))
                (found.state === "not responding" ? silent : lost).push(reason.facts.instrument)
            // With no instrument there is nothing to choose a channel on: the first word says it.
            else if (reason.code !== "no-channel" || !waiting.some(item => item.code === "no-instrument"))
                parts.push(Messages.said(reason))
        }
        if (silent.length > 0)
            parts.unshift(qsTr("%n instrument(s) not responding", "", silent.length))
        if (lost.length > 0)
            parts.unshift(qsTr("%n instrument(s) not reachable", "", lost.length))
        return parts
    }

    // The right side of the status line: the instruments in use, then the roles that work without limits.
    function statusTexts(items, held, notSafe) {
        const found = items.map(item => {
            let text
            switch (item.state) {
            case "connected":
                text = qsTr("%1 connected").arg(item.name)
                break
            case "not reachable":
                text = qsTr("%1 not reachable").arg(item.name)
                break
            case "not responding":
                text = qsTr("%1 not responding").arg(item.name)
                break
            case "connecting":
            case "preparing":
                text = qsTr("%1 connecting").arg(item.name)
                break
            default:
                text = qsTr("%1 not connected").arg(item.name)
            }
            return { text: item.simulated ? qsTr("%1 · Simulated").arg(text) : text, status: item.status }
        })
        for (const entry of held) {
            if (entry.accepted)
                found.push({ text: qsTr("%1: no limits, accepted").arg(heldName(entry)), status: "warn" })
        }
        // a role the core says could not be made safe is red, one only away from zero is amber
        const unsafe = (notSafe ?? []).map(item => item.channel)
        for (const entry of held.filter(entry => entry.away))
            found.push({ text: awayText(entry), status: unsafe.includes(entry.channel) ? "bad" : "warn" })
        return found
    }

    // "gate at 2.000 V": each channel the instruments set away from zero (and has not been told is lost).
    function awayTexts(held) {
        return held.filter(entry => entry.away).map(entry => awayText(entry))
    }
    function awayText(entry) {
        return qsTr("%1 at %2 %3").arg(heldName(entry)).arg(entry.output.value).arg(entry.output.unit)
    }

    // "about 12 s": how long a zero or a walk still takes, at most.
    function estimate(seconds) {
        return qsTr("about %1 s").arg(seconds)
    }

    function isBack(item) {
        return item.problem.code === "lost-at" && item.back
    }

    // The not-safe banner: what is wrong, and for the instruments that came back, what to do.
    function notSafeBanner(items) {
        const back = []
        const rest = []
        for (const item of items) {
            if (isBack(item)) {
                const name = item.channel.split(":")[0]
                if (!back.includes(name))
                    back.push(name)
            } else {
                rest.push(Messages.said(item.problem))
            }
        }
        const sentences = rest.length > 0 ? [rest.join("; ")] : []
        for (const name of back)
            sentences.push(qsTr("%1 is back.").arg(name))
        if (back.length > 0)
            sentences.push(qsTr("Bring outputs to zero to clear this."))
        return { text: sentences.join(" "), back: back.length > 0 }
    }

    // The state line of a ready instruments: "Ready", "Ready · back gate at 2.000 V". The
    // voltage comes first while a channel is away from zero: never a plain "Ready" then.
    function readyLine(inRun, held) {
        const parts = [readyWord(inRun)]
        const away = awayTexts(held)
        if (away.length > 0)
            parts.push(away.join(", "))
        const kept = keptCount(held)
        if (kept > 0)
            parts.push(qsTr("%n channel(s) kept on", "", kept))
        return parts.join(" · ")
    }

    // The instruments in one line, for a card: `{tone, text, action}`. `tone` is an AppStateDot status; `action`
    // is the way out: "zero" (All outputs to 0 V), "instruments" (the Instruments section) or "" (none).
    // `instruments` is `{opening, inRun, ready, notSafe, canZero, waiting, instruments, held}`.
    function summary(instruments) {
        if (instruments.opening)
            return { tone: "busy", text: qsTr("Opening the instruments…"), action: "" }
        if (instruments.notSafe.length > 0)
            return { tone: "bad", text: notSafeBanner(instruments.notSafe).text, action: instruments.canZero ? "zero" : "instruments" } // lint-ok: tone and action codes, not shown
        const away = awayTexts(instruments.held)
        if (instruments.ready || instruments.inRun) {
            return { tone: instruments.inRun ? "accent" : away.length > 0 || instruments.held.some(entry => entry.accepted) ? "warn" : "ok", text: readyLine(instruments.inRun, instruments.held),
                action: away.length > 0 && instruments.canZero && !instruments.inRun ? "zero" : "" } // lint-ok: action codes, not shown
        }
        const reasons = waitingTexts(instruments.waiting, instruments.instruments)
        return { tone: "warn", text: reasons.length > 0 ? qsTr("Not ready · %1").arg(reasons[0]) : qsTr("Not ready"), action: "instruments" } // lint-ok: tone code warn and action code instruments, not shown
    }

    function found(item) {
        return item.description !== "" ? item.description : item.driverName
    }

    // How one driver's search came out: "found", "nothing", "not-searched" or "failed".
    function searchKind(item) {
        switch (item.outcome) {
        case "found": case "nothing":
            return item.outcome
        case "cannot-search": case "unsupported-system":
            return "not-searched" // lint-ok: kind code, not shown
        default:
            // a problem of the plugin itself is said once, in the Model list
            return ["manifest", "not-generated", "duplicate", "wrong-system"].includes(item.problem.code) ? "not-searched" : "failed" // lint-ok: problem codes and kinds, not shown
        }
    }

    // What the Search details dialog says of one driver; `items` are the instruments it found.
    function searchResult(item, items) {
        switch (searchKind(item)) {
        case "found":
            if (items.length > 0)
                return items.map(entry => qsTr("%1 · %2").arg(entry.address).arg(found(entry))).join("\n")
            return qsTr("Nothing found")
        case "nothing":
            return qsTr("Nothing found")
        case "not-searched":
            return item.outcome === "cannot-search"
                ? qsTr("Not searched") + "\n" + qsTr("GPIB and USB instruments cannot be searched: type the address")
                : qsTr("Not searched")
        default:
            return Messages.has(item.problem)
                ? qsTr("Could not search: %1").arg(Messages.said(item.problem))
                : qsTr("Could not search")
        }
    }
}
