pragma Singleton
import QtQuick

// The words of the bench: what the Bench bridge says in codes, as sentences people read.
QtObject {
    function kind(name) {
        switch (name) {
        case "SourceMeter":
            return qsTr("Source meter")
        case "Raw":
            return qsTr("Direct commands")
        default:
            return name
        }
    }

    // "Source meter · Transfer curve": the kind in words and the experiments that need the role.
    function subtitle(entry) {
        const needed = entry.neededBy.join(", ")
        return needed !== "" ? qsTr("%1 · %2").arg(kind(entry.kind)).arg(needed) : kind(entry.kind)
    }

    // The long form of a limit's label: the field's accessible description (the label itself is short, so it never elides).
    function limitDescription(name) {
        return name === "step_delay" ? qsTr("Delay between steps") : ""
    }

    function limitLabel(name) {
        switch (name) {
        case "max_voltage":
            return qsTr("Maximum voltage")
        case "max_step":
            return qsTr("Largest step")
        case "step_delay":
            return qsTr("Step delay")
        default:
            return name
        }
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

    function limitsTone(entry) {
        return entry.limitsState === "set" && !entry.accepted ? "success" : entry.limitsState === "not-needed" ? "" : "warning"  // lint-ok: success and warning are tone names, not shown
    }

    // "smu1·a": the channel as the header says it.
    function channelName(value) {
        return value.split(":").join("·")
    }

    function choiceText(choice, role) {
        const where = choice.channel !== ""
            ? qsTr("%1 · channel %2").arg(choice.instrument).arg(choice.channel) : choice.instrument
        return choice.takenBy !== "" && choice.takenBy !== role ? qsTr("%1 (%2)").arg(where).arg(choice.takenBy) : where
    }

    function missingText(entry) {
        return entry.missingCode === "simulated-off"
            ? qsTr("%1 is simulated, turned off in Settings").arg(entry.missingInstrument)
            : qsTr("%1 is not on this PC").arg(entry.missingInstrument)
    }

    function instrumentStatus(item) {
        if (item.problem !== "")
            return item.problem
        switch (item.state) {
        case "preparing":
            return qsTr("Preparing the driver (first time only)")
        case "connecting":
            return qsTr("Connecting")
        case "connected":
            return qsTr("Connected")
        case "not reachable":
            return item.reason !== "" ? qsTr("Not reachable: %1").arg(item.reason) : qsTr("Not reachable")
        case "not responding":
            return item.reason !== "" ? qsTr("Not responding: %1").arg(item.reason) : qsTr("Not responding")
        default:
            return qsTr("Not connected")
        }
    }

    function instrumentDescription(item) {
        return item.identity !== "" ? item.identity : item.driverName
    }

    function isBad(item) {
        return item.status === "bad"
    }

    // The header's reasons, in words, from `Bench.waiting` (`instruments` says which are not reachable, `roles`
    // why an instrument is missing).
    function waitingTexts(waiting, instruments, roles) {
        const lost = []
        const parts = []
        for (const reason of waiting) {
            const found = instruments.find(item => item.name === reason.instrument)
            switch (reason.code) {
            case "no-instrument":
                parts.push(qsTr("no instrument"))
                break
            case "no-channel":
                parts.push(qsTr("no channel chosen"))
                break
            case "not-connected":
                if (found && isBad(found))
                    lost.push(reason.instrument)
                else
                    parts.push(qsTr("%1 not connected").arg(reason.instrument))
                break
            case "connecting":
                parts.push(qsTr("%1 connecting").arg(reason.instrument))
                break
            case "missing":
                const entry = roles.find(item => item.name === reason.role)
            parts.push(qsTr("%1: %2").arg(reason.role).arg(missingText(entry ?? { missingCode: "", missingInstrument: reason.instrument })))
                break
            case "no-limits":
                parts.push(qsTr("%1 has no limits").arg(reason.role))
                break
            case "limits-incomplete":
                parts.push(qsTr("%1: limits incomplete").arg(reason.role))
                break
            case "not-safe":
                parts.push(qsTr("%1 is not at zero").arg(reason.role))
                break
            case "zeroing":
                parts.push(qsTr("bringing outputs to zero"))
                break
            case "paused":
                parts.push(qsTr("paused for a run"))
                break
            default:
                parts.push(reason.code)
            }
        }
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
            return qsTr("The bench file of this group could not be read. A copy is kept in %1.").arg(item.detail[0])
        case "role-kind-conflict":
            return qsTr("%1 is declared as two different kinds: %2.").arg(item.detail[0]).arg(item.detail.slice(1).join(", "))
        case "open-failed":
            return qsTr("The bench could not be opened: %1").arg(item.detail[0])
        case "run-refused":
            return qsTr("%1 refused to start: %2").arg(item.detail[0]).arg(item.detail[1])
        case "set-failed":
            return qsTr("%1 could not be set: %2").arg(item.detail[0]).arg(item.detail[1])
        case "thread-failed":
            return qsTr("%1 stopped answering: %2").arg(item.detail[0]).arg(item.detail[1])
        default:
            return qsTr("Something went wrong: %1").arg(item.detail.join(" "))
        }
    }

    // A channel that could not be made safe, for the leaving sheet.
    function notSafe(item) {
        if (item.reason === "lost")
            return qsTr("%1 was lost with %2 at %3 %4: check the instrument").arg(item.channel.split(":")[0]).arg(item.role).arg(item.value).arg(item.unit)
        if (item.reason === "close-failed")
            return item.detail !== "" ? qsTr("The bench did not close: %1").arg(item.detail) : qsTr("The bench did not close")
        if (item.reason === "zero-failed")
            return item.detail !== "" ? qsTr("The outputs could not be brought to zero: %1").arg(item.detail) : qsTr("The outputs could not be brought to zero")
        if (item.reason === "did not finish in time")
            return qsTr("%1 did not reach zero in time").arg(item.role)
        // The driver's own words follow, as it wrote them.
        return item.reason !== "" ? qsTr("%1 could not be brought to zero: %2").arg(item.role).arg(item.reason) : qsTr("%1 could not be brought to zero").arg(item.role)
    }

    // The right side of the status line: the instruments in use, then the roles that work without limits.
    function statusTexts(items, roles) {
        const found = items.map(item => {
            let text
            switch (item.state) {
            case "connected":
                text = qsTr("%1 connected").arg(item.name)
                break
            case "not reachable":
            case "not responding":
                text = qsTr("%1 not reachable").arg(item.name)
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
                found.push({ text: qsTr("%1: no limits").arg(role.name), status: "warn" })
        }
        return found
    }

    function found(item) {
        return item.description !== "" ? item.description : item.driverName
    }

    function searched(item) {
        switch (item.outcome) {
        case "nothing":
            return qsTr("%1: nothing found").arg(item.driverName)
        case "cannot-search":
            return qsTr("%1: cannot search; add it by address").arg(item.driverName)
        default:
            return item.detail !== "" ? qsTr("%1: %2").arg(item.driverName).arg(item.detail) : qsTr("%1: could not search").arg(item.driverName)
        }
    }
}
