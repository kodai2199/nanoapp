pragma Singleton
import QtQuick

// The words of the experiments: what the bridges say in codes (why an experiment cannot start, what a
// refused action was), as sentences people read, and the way out each one has. One word per state,
// wherever it is shown: the list, the page and the queue use these (the pages extend this file).
QtObject {
    // A kind of role in words, singular or plural: "source meter".
    function kind(name, count) {
        switch (name) {
        case "SourceMeter":
            return count === 1 ? qsTr("source meter") : qsTr("source meters")
        case "Raw":
            return qsTr("direct commands")
        default:
            return name
        }
    }

    // "Needs gate, drain: source meters", roles grouped by kind in the order they are declared.
    function needs(roles) {
        if (roles.length === 0)
            return qsTr("Needs no instrument")
        const kinds = []
        const names = {}
        for (const role of roles) {
            if (!names[role.kind]) {
                names[role.kind] = []
                kinds.push(role.kind)
            }
            names[role.kind].push(role.name)
        }
        const parts = kinds.map(item => qsTr("%1: %2").arg(names[item].join(", ")).arg(kind(item, names[item].length)))
        return qsTr("Needs %1").arg(parts.join("; "))
    }

    // How many experiments the list holds and how many plugins could not be read.
    function count(offers) {
        const unreadable = offers.filter(offer => offer.problem !== "").length
        const found = offers.length - unreadable
        const line = qsTr("%n experiment(s) found", "", found)
        return unreadable > 0 ? qsTr("%1 · %2").arg(line).arg(qsTr("%n plugin(s) cannot be read", "", unreadable)) : line
    }

    // The folders plugins are looked for in, as one phrase.
    function folders(list) {
        if (list.length < 2)
            return list.join("")
        return qsTr("%1 and %2").arg(list.slice(0, -1).join(", ")).arg(list[list.length - 1])
    }

    // Where the plugins are looked for, as one sentence (no full stop); no folder exists yet: say so.
    function lookedFor(list) {
        if (list.length === 0)
            return qsTr("No plugins folder exists yet")
        return qsTr("Plugins are looked for in %1").arg(folders(list))
    }

    // Seconds as minutes and seconds: "0:42".
    function clock(seconds) {
        const whole = Math.max(0, Math.floor(seconds))
        const rest = whole % 60
        return (Math.floor(whole / 60)) + ":" + (rest < 10 ? "0" : "") + rest
    }

    // Why an experiment cannot start, as one sentence; `blocker` is {code, detail: [..]}.
    function blocker(blocker) {
        const detail = blocker.detail ?? []
        switch (blocker.code) {
        case "run-active":
            return qsTr("A run is going: %1").arg(detail[0])
        case "not-safe":
            return qsTr("NOT safe: %1 may still be live").arg(detail[0])
        case "preparing":
            return qsTr("Plugin not prepared yet (first time only)")
        case "missing-role":
            return qsTr("Needs %1: no channel chosen").arg(detail[0])
        case "wrong-kind":
            return qsTr("%1 needs this kind of instrument: %2 (not %3)").arg(detail[0]).arg(kind(detail[1], 1)).arg(kind(detail[2], 1))
        case "not-connected":
            return qsTr("%1 is not connected").arg(detail[1])
        case "limits-incomplete":
            return qsTr("%1 has incomplete limits").arg(detail[0])
        case "no-limits":
            return qsTr("%1 has no limits").arg(detail[0])
        case "output-not-zero":
            return qsTr("%1 is %2 V: bring outputs to zero first").arg(detail[0]).arg(Number(detail[1]).toFixed(3))
        case "bench-busy":
            return qsTr("The bench is busy")
        case "unknown-experiment":
            return qsTr("This experiment is not there any more")
        case "closed":
            return qsTr("The group is closing")
        case "unavailable":
            return detail.length > 0 && detail[0] !== "" ? detail[0] : qsTr("Runs are not available")
        default:
            return qsTr("Cannot start")
        }
    }

    // The way out of a blocker: "bench" (the Bench section), "run" (the page of the run that goes),
    // "prepare" (build the plugin's environment) or "" (none).
    function blockerAction(blocker) {
        switch (blocker.code) {
        case "not-safe":
        case "missing-role":
        case "wrong-kind":
        case "not-connected":
        case "limits-incomplete":
        case "no-limits":
        case "output-not-zero":
        case "bench-busy":
            return "bench" // lint-ok: a code, not shown
        case "run-active":
            return "run" // lint-ok: a code, not shown
        case "preparing":
            return "prepare" // lint-ok: a code, not shown
        default:
            return ""
        }
    }

    // The name of a way out, on its button or link.
    function actionText(action) {
        switch (action) {
        case "bench":
            return qsTr("Go to the bench")
        case "run":
            return qsTr("Go to the run")
        case "prepare":
            return qsTr("Prepare")
        case "cancel":
            return qsTr("Cancel")
        case "open":
            return qsTr("Open")
        default:
            return ""
        }
    }

    // The one line that says whether an experiment can start: {tone, text, action}. `tone` is an
    // AppStateDot status; `action` a way out (see `blockerAction`, or "cancel" while preparing). `now`
    // is the clock in seconds, as `offer.since` is.
    function status(offer, now) {
        if (offer.problem !== "")
            return { tone: "bad", text: qsTr("Not listed as an experiment"), action: "" }
        if (offer.preparing)
            return { tone: "busy", text: qsTr("Preparing plugin (first time only) · %1").arg(clock(now - offer.since)), action: "cancel" } // lint-ok: cancel is a code, not shown
        const first = offer.blocker ?? {}
        if (first.code === undefined)
            return { tone: "ok", text: qsTr("Ready"), action: "" }
        return { tone: first.code === "not-safe" ? "bad" : "warn", text: blocker(first), action: blockerAction(first) }
    }

    // A refused action of the list, as one sentence.
    function refusal(action, code, detail) {
        switch (code) {
        case "not-found":
            return qsTr("That experiment is not there any more: look again")
        case "unreadable":
            return qsTr("That plugin cannot be read, so it cannot be opened")
        case "uv-missing":
            return qsTr("The plugin cannot be prepared: uv is not installed")
        case "lock-outdated":
            return qsTr("The plugin cannot be prepared: its lock file is out of date")
        case "lock-missing":
            return qsTr("The plugin cannot be prepared: it has no lock file")
        case "build-failed":
            return detail !== "" ? qsTr("The plugin could not be prepared: %1").arg(detail) : qsTr("The plugin could not be prepared")
        default:
            return detail !== "" ? qsTr("Something went wrong: %1").arg(detail) : qsTr("Something went wrong")
        }
    }
}
