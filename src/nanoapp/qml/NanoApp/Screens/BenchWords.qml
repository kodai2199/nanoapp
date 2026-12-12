pragma Singleton
import QtQuick
import NanoApp.Bridge

// The words of the bench: what the Bench bridge says in codes, as sentences people read.
QtObject {
    // A limit field that outlives its limit for a moment (the role changed, or the card is going away) reads blank.
    readonly property var blankLimit: ({ name: "", label: "", unit: "", text: "", error: "", good: "", fromFile: false })

    // A role in a person's words, from the bench's entry (`label`, `index`): "Gate", or for the place of a
    // list role "Sources 2" (counted from 1). Never the binding name ("sources[1]").
    function roleName(entry) {
        const label = entry.label || entry.role || entry.name
        return (entry.index ?? -1) >= 0 ? qsTr("%1 %2").arg(label).arg(entry.index + 1) : label
    }

    // The same from a binding name and the bench's `roles` (a name the bench does not list: its base and place).
    function roleNameOf(roles, name) {
        const entry = (roles ?? []).find(item => item.name === name)
        if (entry)
            return roleName(entry)
        // a role the bench no longer lists ("sources[1]"): its place from 1, never the brackets.
        const place = /^(.+)\[(\d+)\]$/.exec(String(name))
        return place ? qsTr("%1 %2").arg(place[1].charAt(0).toUpperCase() + place[1].slice(1)).arg(Number(place[2]) + 1) : name
    }

    // "1 to 6": how many channels a list role takes (`max` -1: no limit).
    function listRange(list) {
        return list.max < 0 ? qsTr("%1 or more").arg(list.min)
            : list.min === list.max ? qsTr("exactly %1").arg(list.min)
            : qsTr("%1 to %2").arg(list.min).arg(list.max)
    }

    // "DC source · 1 to 6": a list role's kind and its range (who uses it is a line of its own).
    function listSubtitle(block) {
        return [block.kindLabel, listRange(block)].join(" · ")
    }

    // Why the box that adds a channel is off, when it is ("" when it works).
    function addReason(block, inRun) {
        if (inRun)
            return qsTr("In a run")
        if (block.max >= 0 && block.count >= block.max)
            return qsTr("Full: at most %1.").arg(block.max)
        return block.choices.length === 0 ? qsTr("No free channel.") : ""
    }

    // The box that adds a channel: the kind in words.
    function addText(list) {
        return qsTr("Add a %1").arg(list.kindLabel)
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

    // "gate and drain", "a, b and c": names in one phrase.
    function list(items) {
        if (items.length < 2)
            return items.join("")
        return qsTr("%1 and %2").arg(items.slice(0, -1).join(", ")).arg(items[items.length - 1])
    }

    // "Used by Transfer curve": the experiments that need the role (the kind in words when none does).
    function subtitle(entry) {
        return entry.neededBy.length > 0 ? qsTr("Used by %1").arg(list(entry.neededBy)) : entry.kindLabel
    }

    // "Transfer curve needs gate and drain: choose a channel for each.": only what is missing, from the roles' own
    // facts (a role needed by an experiment with no channel, a list that has fewer than it asks); "" when nothing is.
    function rolesNeed(roles, lists) {
        const experiments = []
        for (const role of roles) {
            for (const name of role.neededBy) {
                if (!experiments.includes(name))
                    experiments.push(name)
            }
        }
        if (experiments.length === 0)
            return ""
        const optional = roles.filter(role => (role.onlyFor || []).length > 0)
        const open = roles.filter(role => role.neededBy.length > 0 && role.channel === "" && (role.onlyFor || []).length === 0)
        const short = Object.keys(lists ?? ({})).map(key => lists[key]).filter(block => block.count > 0 && block.count < block.min)
        const names = open.map(role => roleName(role)).concat(short.map(block => block.label))
        if (names.length === 0)
            return optional.map(role => qsTr("%1: only for %2").arg(roleName(role)).arg(list(role.onlyFor))).join("; ") + (optional.length > 0 ? "." : "")
        const wanting = []
        for (const role of open.concat(short)) {
            for (const name of role.neededBy) {
                if (!wanting.includes(name))
                    wanting.push(name)
            }
        }
        if (names.length === 1) {
            return wanting.length === 1
                ? qsTr("%1 needs %2: choose its channel.").arg(wanting[0]).arg(names[0])
                : qsTr("%1 need %2: choose its channel.").arg(list(wanting)).arg(names[0])
        }
        return wanting.length === 1
            ? qsTr("%1 needs %2: choose the channel for each.").arg(wanting[0]).arg(list(names))
            : qsTr("%1 need %2: choose the channel for each.").arg(list(wanting)).arg(list(names))
    }

    // A reading in the SI form the channel rows use: "x 1.20 mV" (the quantity first, as the driver names it).
    function readingSi(item, rich) {
        return rich ? qsTr("%1 %2").arg(escaped(fieldName(item))).arg(amountRich(item.value, item.unit))
                    : qsTr("%1 %2").arg(fieldName(item)).arg(Format.amount(item.value, item.unit))
    }

    // The readings of a channel row, the ones that carry a value, the kind's primary reading first (the role's
    // own order says it).
    function readingsSi(readings) {
        return (readings ?? []).filter(item => item.value !== "–").map(item => readingSi(item))
    }

    // How many kept channels the status line counts that its voltages do not already say.
    function keptCount(roles) {
        return roles.filter(role => !!role.kept && !role.away && !role.keepOnly).length
    }

    // "5 V · 0.1 V · 0.05 s": a list member's limits, the values alone (the fields name them); "No limits" when none is set.
    function limitsSummary(entry) {
        const set = entry.limits.filter(item => item.text !== "")
        return set.length > 0 ? set.map(item => item.unit !== "" ? item.text + " " + item.unit : item.text).join(" · ") : qsTr("No limits")
    }

    // Beside the address field: an address as the instrument's own standard writes it.
    readonly property string addressExample: "GPIB0::24::INSTR" // lint-ok: an address format, not shown as words

    // What a reading is, in a word: the value the channel is set to, or what it measures.
    function readingLabel(reading, index) {
        const set = reading ? reading.set : index === 0
        return set ? qsTr("set") : qsTr("measured")
    }

    // A role's readings on one line: "set 0.000 V · measured 1.24 pA" (the same words as the bench's cards).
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
    // `label`: the label the kind gives the limit (the bench's `label`), else our words, else the name.
    function limitLabel(name, label) {
        if (label)
            return label
        switch (name) {
        case "max_voltage":
            return qsTr("Maximum voltage")
        case "max_step":
            return qsTr("Largest jump")
        case "step_delay":
            return qsTr("Wait between steps")
        default:
            // a limit the author gave no label: its name as words ("max_frequency" -> "Max frequency")
            return name.length > 0 ? (name.charAt(0).toUpperCase() + name.slice(1)).split("_").join(" ") : name
        }
    }

    // "Maximum voltage 10 V · Largest jump 0.5 V": a role's limits (`{name, text, unit}` each), as the bench and the
    // instruments cards word them; a limit with no value is left out.
    function limitsLine(items) {
        return items.filter(item => item.text !== "")
            .map(item => qsTr("%1 %2").arg(limitLabel(item.name, item.label)).arg(item.unit !== "" ? item.text + " " + item.unit : item.text)).join(" · ")
    }

    // The tag of a channel card: its tone is the second part.
    function limitsTag(entry) {
        if (entry.limitsState === "not-needed")
            return ""
        if (entry.accepted)
            return qsTr("No limits, accepted")
        if (entry.limitsState === "set")
            return qsTr("Limits set")
        return entry.limitsState === "none" ? qsTr("No limits") : qsTr("Limits incomplete")
    }

    // The tag a locked card wears in its header (the instruments are on loan to a run); "" when not.
    function inRunTag(locked) {
        return locked ? qsTr("In a run") : ""
    }
    // First word of the header's status line: the bench is ready, or a run has the instruments.
    function readyWord(inRun) {
        return inRun ? qsTr("In a run") : qsTr("Ready")
    }
    function limitsTone(entry) {
        return entry.limitsState === "set" && !entry.accepted ? "success" : entry.limitsState === "not-needed" ? "" : "warning"  // lint-ok: success and warning are tone names, not shown
    }

    // "smu1·a": the channel as the header says it.
    function channelName(value) {
        return value.split(":").join(" · ")
    }

    function choiceText(choice, role, roles) {
        const where = choice.channel !== ""
            ? qsTr("%1 · channel %2").arg(choice.instrument).arg(choice.channel) : choice.instrument
        const text = choice.takenBy !== "" && choice.takenBy !== role ? qsTr("%1 (%2)").arg(where).arg(roleNameOf(roles, choice.takenBy)) : where
        return choice.simulated ? qsTr("%1 · Simulated").arg(text) : text
    }

    function missingText(entry) {
        return entry.missingCode === "simulated-off"
            ? qsTr("%1 is simulated, turned off in Settings").arg(entry.missingInstrument)
            : qsTr("%1 is not on this PC").arg(entry.missingInstrument)
    }

    // Why a channel cannot be set now: the core's code, in words.
    function cannotSet(entry) {
        switch (entry.cannotSetWhy) {
        case "":
            return ""
        case "no-setting":
            return qsTr("%1 has nothing to set").arg(roleName(entry))
        case "not-bound":
            return entry.missingCode !== "" ? missingText(entry) : qsTr("no channel chosen")
        case "busy":
            return qsTr("wait for the bench to finish")
        case "not-connected":
            return qsTr("%1 is not connected").arg(entry.channel.split(":")[0])
        case "no-limits":
            return qsTr("%1 has no limits").arg(roleName(entry))
        default:
            return entry.cannotSetWhy
        }
    }

    // The line under the bench's title: what to do next (the bridge's `todo`: a code and the name it is about).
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
            return qsTr("Bench ready. Next: choose an experiment.")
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
        case "roles":
            return qsTr("Roles")
        }
        return qsTr("Safety limits")
    }

    function stepName(step) {
        return "check" + step.charAt(0).toUpperCase() + step.slice(1) // lint-ok: an item's name, not shown
    }

    // Why an instrument is not reachable or not responding, in the app's language: the core's `reason` with
    // its `reasonCode` and `reasonFacts` (a plugin that cannot be found or built), worded as Settings words them.
    function reasonText(item) {
        return SettingsWords.problemText({ problem: item.reason, problemCode: item.reasonCode, problemFacts: item.reasonFacts })
    }

    // `now` is the bridge's clock (`Bench.now()`), the same one `item.since` was read from.
    // The card's line: the reason in a few words, so that it fits the card's two lines.
    function instrumentStatus(item, now) {
        return statusOf(item, now, true)
    }

    // The whole sentence of the same line (the card's tooltip and the instrument's menu).
    function instrumentStatusFull(item, now) {
        return statusOf(item, now, false)
    }

    // The whole line when there is a reason or a problem behind it, else "" (nothing more to say).
    function instrumentWhy(item) {
        return item.problem !== "" || item.reason !== "" ? statusOf(item, 0, false) : ""
    }

    function statusOf(item, now, short) {
        if (item.problem !== "")
            return short ? SettingsWords.problemShort(item) : SettingsWords.problemText(item)
        const said = short
            ? SettingsWords.problemShort({ problem: item.reason, problemCode: item.reasonCode, problemFacts: item.reasonFacts })
            : reasonText(item)
        switch (item.state) {
        case "preparing":
            return qsTr("Preparing (first time only) · %1").arg(Format.elapsed(now - item.since))
        case "connecting":
            return qsTr("Connecting")
        case "connected":
            return qsTr("Connected")
        case "not reachable":
            return item.reason !== "" ? qsTr("Not reachable: %1").arg(said) : qsTr("Not reachable")
        case "not responding":
            return item.reason !== "" ? qsTr("Not responding: %1").arg(said) : qsTr("Not responding")
        default:
            return qsTr("Not connected")
        }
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

    // The header's reasons, in words, from `Bench.waiting` (`instruments` says which are not reachable, `roles`
    // why an instrument is missing).
    function waitingTexts(waiting, instruments, roles, lists) {
        const lost = []
        const silent = []
        const parts = []
        for (const reason of waiting) {
            const found = instruments.find(item => item.name === reason.instrument)
            switch (reason.code) {
            case "no-instrument":
                parts.push(qsTr("no instrument"))
                break
            case "no-channel":
                // With no instrument there is nothing to choose a channel on: the first word says it.
                if (!waiting.some(item => item.code === "no-instrument"))
                    parts.push(qsTr("no channel chosen"))
                break
            case "not-connected":
                if (found && isBad(found))
                    (found.state === "not responding" ? silent : lost).push(reason.instrument)
                else
                    parts.push(qsTr("%1 not connected").arg(reason.instrument))
                break
            case "connecting":
                parts.push(qsTr("%1 connecting").arg(reason.instrument))
                break
            case "missing":
                const entry = roles.find(item => item.name === reason.role)
            parts.push(qsTr("%1: %2").arg(roleNameOf(roles, reason.role)).arg(missingText(entry ?? { missingCode: "", missingInstrument: reason.instrument })))
                break
            case "no-limits":
                parts.push(qsTr("%1 has no limits").arg(roleNameOf(roles, reason.role)))
                break
            case "limits-incomplete":
                parts.push(qsTr("%1: limits incomplete").arg(roleNameOf(roles, reason.role)))
                break
            case "not-safe":
                parts.push(qsTr("%1 is not at zero").arg(roleNameOf(roles, reason.role)))
                break
            case "short":
            // a list role below its minimum: the list's own label, and how many it wants at least
            parts.push(qsTr("%1 needs at least %2").arg(lists?.[reason.role]?.label ?? roleNameOf(roles, reason.role)).arg(lists?.[reason.role]?.min ?? 1))
            break
        case "zeroing":
                parts.push(qsTr("bringing outputs to zero"))
                break
            case "paused":
                parts.push(qsTr("paused for a run"))
                break
            case "in-run":
                parts.push(qsTr("a run goes"))
                break
            default:
                parts.push(reason.code)
            }
        }
        if (silent.length > 0)
            parts.unshift(qsTr("%n instrument(s) not responding", "", silent.length))
        if (lost.length > 0)
            parts.unshift(qsTr("%n instrument(s) not reachable", "", lost.length))
        return parts
    }

    // The sentence under a limit or "Set to" field that the core refused.
    function fieldError(code, detail) {
        switch (code) {
        case "":
            return ""
        case "invalid":
            switch (detail) {
            case "negative":
                return qsTr("Not below zero.")
            case "zero-step":
                return qsTr("Above zero.")
            case "not-finite":
                return qsTr("A finite number.")
            default:
                // "too-large 60": the bound follows the reason
                if (typeof detail === "string" && detail.startsWith("too-large "))
                    return qsTr("At most %1 s.").arg(detail.slice("too-large ".length))  // lint-ok: "too-large " is the reason the bridge puts before the bound, not shown
                return qsTr("A number, please.")
            }
        case "below-output":
            return qsTr("Below what the channel is at now (%1).").arg(detail)
        case "output-not-zero":
            return qsTr("Bring outputs to zero first.")
        case "busy":
            return qsTr("Wait for the channel to arrive.")
        case "beyond-limit":
            return qsTr("Beyond the safety limit (%1).").arg(detail)
        default:
            return Messages.bench(code, detail)
        }
    }

    // One of `Bench.problems`.
    function problem(item) {
        switch (item.code) {
        case "damaged-instruments":
            return qsTr("The list of instruments could not be read. A copy is kept in %1.").arg(item.detail[0])
        case "damaged-bench":
            return qsTr("The bench file of this project could not be read. A copy is kept in %1.").arg(item.detail[0])
        case "list-shape-conflict":
            return qsTr("Experiments disagree on how many channels %1 takes (%2 to %3). Change one of them.").arg(item.detail[0]).arg(item.detail[1]).arg(item.detail[2])
        case "role-shape-conflict":
            return qsTr("%1 is one channel in one experiment and a list in another. Change one of them.").arg(item.detail[0])
        case "role-kind-conflict":
            return qsTr("%1 is declared as two different kinds: %2.").arg(item.detail[0]).arg(item.detail.slice(1).join(", "))
        case "open-failed":
            return qsTr("The bench could not be opened: %1").arg(item.detail[0])
        case "run-refused":
            return qsTr("%1 refused to start: %2").arg(item.detail[0]).arg(detailText(item))
        case "set-failed":
            return qsTr("%1 could not be set: %2").arg(item.detail[0]).arg(detailText(item))
        case "thread-failed":
            return qsTr("%1 stopped answering: %2").arg(item.detail[0]).arg(item.detail[1])
        default:
            return qsTr("Something went wrong: %1").arg(item.detail.join(" "))
        }
    }

    // The last words of a bench problem (what a worker or an instrument said), in the app's language.
    function detailText(item) {
        return SettingsWords.problemText({ problem: item.detail[item.detail.length - 1], problemCode: item.reasonCode, problemFacts: item.reasonFacts })
    }

    // A channel that could not be made safe, for the leaving sheet.
    function notSafe(item, roles) {
        if (item.reason === "lost")
            return qsTr("%1 was lost with %2 at %3 %4: check the instrument").arg(item.channel.split(":")[0]).arg(roleNameOf(roles, item.role)).arg(item.value).arg(item.unit)
        if (item.reason === "close-still-running" && item.role === "")
            return qsTr("The bench was still closing")
        if (item.reason === "close-failed")
            return item.detail !== "" ? qsTr("The bench did not close: %1").arg(item.detail)
                : item.role === "" ? qsTr("The bench did not close cleanly: check the instruments") : qsTr("The bench did not close")
        if (item.reason === "zero-failed")
            return item.detail !== "" ? qsTr("The outputs could not be brought to zero: %1").arg(item.detail) : qsTr("The outputs could not be brought to zero")
        if (item.reason === "did not finish in time")
            return qsTr("%1 did not reach zero in time").arg(roleNameOf(roles, item.role))
        // The driver's own words follow, as it wrote them; the worker's, in the app's language.
        return item.reason !== "" ? qsTr("%1 could not be brought to zero: %2").arg(roleNameOf(roles, item.role)).arg(reasonText(item)) : qsTr("%1 could not be brought to zero").arg(roleNameOf(roles, item.role))
    }

    // The right side of the status line: the instruments in use, then the roles that work without limits.
    function statusTexts(items, roles, notSafe) {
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
        for (const role of roles) {
            if (role.accepted)
                found.push({ text: qsTr("%1: no limits, accepted").arg(roleName(role)), status: "warn" })
        }
        // a role the core says could not be made safe is red, one only away from zero is amber
        const unsafe = (notSafe ?? []).map(item => item.role)
        for (const role of roles.filter(role => role.channel !== "" && role.away))
            found.push({ text: awayText(role), status: unsafe.includes(role.name) ? "bad" : "warn" })
        return found
    }

    // "gate at 2.000 V": each channel the bench set away from zero (and has not been told is lost).
    function awayTexts(roles) {
        return roles.filter(role => role.channel !== "" && role.away).map(role => awayText(role))
    }
    function awayText(role) {
        return qsTr("%1 at %2 %3").arg(roleName(role)).arg(role.output.value).arg(role.output.unit)
    }

    // "about 12 s": how long a zero or a walk still takes, at most.
    function estimate(seconds) {
        return qsTr("about %1 s").arg(seconds)
    }

    // A channel lost with an output up whose instrument answers again (the bridge says `back`).
    function isBack(item) {
        return item.reason === "lost" && item.back
    }

    // The not-safe banner: what is wrong, and for the instruments that came back, what to do.
    function notSafeBanner(items, roles) {
        const back = []
        const rest = []
        for (const item of items) {
            if (isBack(item)) {
                const name = item.channel.split(":")[0]
                if (!back.includes(name))
                    back.push(name)
            } else {
                rest.push(notSafe(item, roles))
            }
        }
        const sentences = rest.length > 0 ? [rest.join("; ")] : []
        for (const name of back)
            sentences.push(qsTr("%1 is back.").arg(name))
        if (back.length > 0)
            sentences.push(qsTr("Bring outputs to zero to clear this."))
        return { text: sentences.join(" "), back: back.length > 0 }
    }

    // The state line of a ready bench: "Ready · limits set", "Ready · gate at 2.000 V · limits set". The
    // voltage comes first while a channel is away from zero: never a plain "Ready" then.
    function readyLine(inRun, roles) {
        const bound = roles.filter(entry => entry.channel !== "")
        const unlimited = bound.filter(entry => entry.accepted)
        const parts = [readyWord(inRun)]
        const away = awayTexts(roles)
        if (away.length > 0)
            parts.push(away.join(", "))
        const kept = keptCount(roles)
        if (kept > 0)
            parts.push(qsTr("%n channel(s) kept on", "", kept))
        if (bound.length > 0) {
            parts.push(unlimited.length === 0 ? qsTr("limits set")
                : unlimited.length === bound.length ? qsTr("no limits, accepted")
                : qsTr("%1 without limits").arg(unlimited.map(entry => roleName(entry)).join(", ")))
        }
        return parts.join(" · ")
    }

    // The bench in one line, for a card: `{tone, text, action}`. `tone` is an AppStateDot status; `action`
    // is the way out: "zero" (All outputs to 0 V), "bench" (the Bench section) or "" (none).
    // `bench` is `{opening, inRun, ready, notSafe, canZero, waiting, instruments, roles, lists}`.
    function summary(bench) {
        if (bench.opening)
            return { tone: "busy", text: qsTr("Opening the bench…"), action: "" }
        if (bench.notSafe.length > 0)
            return { tone: "bad", text: notSafeBanner(bench.notSafe, bench.roles).text, action: bench.canZero ? "zero" : "bench" } // lint-ok: tone and action codes, not shown
        const away = awayTexts(bench.roles)
        if (bench.ready || bench.inRun) {
            return { tone: bench.inRun ? "accent" : away.length > 0 || bench.roles.some(entry => entry.channel !== "" && entry.accepted) ? "warn" : "ok", text: readyLine(bench.inRun, bench.roles),
                action: away.length > 0 && bench.canZero && !bench.inRun ? "zero" : "" } // lint-ok: action codes, not shown
        }
        const reasons = waitingTexts(bench.waiting, bench.instruments, bench.roles, bench.lists)
        return { tone: "warn", text: reasons.length > 0 ? qsTr("Not ready · %1").arg(reasons[0]) : qsTr("Not ready"), action: "bench" } // lint-ok: tone code warn and action code bench, not shown
    }

    // One role on one line: "smu1 · a · 25 V" (its channel and limits), or what is missing.
    function roleLine(entry) {
        if (entry.channel === "")
            return qsTr("no channel chosen")
        const limits = entry.limitsState === "set" ? limitsSummary(entry) : limitsTag(entry)
        return limits !== "" ? qsTr("%1 · %2").arg(channelName(entry.channel)).arg(limits) : channelName(entry.channel)
    }

    function found(item) {
        return item.description !== "" ? item.description : item.driverName
    }

    function searched(item) {
        switch (item.outcome) {
        case "nothing":
            return qsTr("%1: nothing found").arg(item.driverName)
        case "cannot-search":
            return qsTr("GPIB and USB instruments cannot be searched: type the address")
        case "unsupported-system":
            return qsTr("%1: not searched").arg(item.driverName)
        default:
            // a problem of the plugin itself is said once, in the Model list above
            if (["manifest", "not-generated", "duplicate", "wrong-system"].includes(item.detailCode)) // lint-ok: problem codes, not shown
                return qsTr("%1: not searched").arg(item.driverName)
            return item.detail !== ""
                ? qsTr("%1: %2").arg(item.driverName).arg(SettingsWords.problemText({ problem: item.detail, problemCode: item.detailCode, problemFacts: item.detailFacts }))
                : qsTr("%1: could not search").arg(item.driverName)
        }
    }
}
