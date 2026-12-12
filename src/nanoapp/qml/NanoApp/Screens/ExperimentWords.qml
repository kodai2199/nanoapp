pragma Singleton
import QtQuick
import NanoApp.Bridge

// The words of the experiments: what the bridges say in codes (why an experiment cannot start, what a
// refused action was), as sentences people read, and the way out each one has. One word per state,
// wherever it is shown: the list, the page and the queue use these (the pages extend this file).
QtObject {
    // "Needs a gate and a drain (source meters)": the roles grouped by kind, in the order declared.
    function needs(roles) {
        if (roles.length === 0)
            return qsTr("Needs no instrument")
        const kinds = []
        const names = {}
        for (const role of roles) {
            if (!names[role.kindLabel]) {
                names[role.kindLabel] = []
                kinds.push(role.kindLabel)
            }
            names[role.kindLabel].push(qsTr("a %1").arg(role.name))
        }
        const parts = kinds.map(item => qsTr("%1 (%2)").arg(list(names[item])).arg(item))
        return qsTr("Needs %1").arg(parts.join("; "))
    }

    // "a, b and c".
    function list(items) {
        if (items.length < 2)
            return items.join("")
        return qsTr("%1 and %2").arg(items.slice(0, -1).join(", ")).arg(items[items.length - 1])
    }

    // How many experiments the list holds and how many plugins could not be read.
    function count(offers) {
        const faulty = offers.filter(offer => offer.problem !== "")
        const found = offers.length - faulty.length
        const line = qsTr("%n experiment(s) found", "", found)
        // by cause: a duplicate or a manifest not synced is not an unreadable one
        const count = code => faulty.filter(offer => (offer.problemCode ?? "") === code).length
        const unreadable = count("manifest") // lint-ok: a problem code, not shown
        const unsynced = count("not-generated") // lint-ok: a problem code, not shown
        const twice = count("duplicate") // lint-ok: a problem code, not shown
        const other = faulty.length - unreadable - unsynced - twice
        const causes = [
            unreadable > 0 ? qsTr("%n plugin(s) cannot be read", "", unreadable) : "",
            unsynced > 0 ? qsTr("%n plugin(s) need their manifest synced", "", unsynced) : "",
            twice > 0 ? qsTr("%n plugin(s) found twice", "", twice) : "",
            other > 0 ? qsTr("%n plugin(s) cannot be used", "", other) : ""
        ].filter(text => text !== "")
        return causes.length > 0 ? qsTr("%1 · %2").arg(line).arg(causes.reduce((all, text) => qsTr("%1 · %2").arg(all).arg(text))) : line
    }

    // The folders plugins are looked for in, as one phrase.
    function folders(list) {
        if (list.length < 2)
            return list.join("")
        return qsTr("%1 and %2").arg(list.slice(0, -1).join(", ")).arg(list[list.length - 1])
    }

    // The empty state's second line: where experiments are put (no folder exists yet: said plainly).
    function emptyText(list) {
        if (list.length === 0)
            return qsTr("Experiments come in plugins, and no plugins folder exists yet.")
        return qsTr("Experiments come in plugins: put them in %1.").arg(folders(list))
    }

    // What stands before the folder links under the cards.
    function lookedFor(list) {
        return list.length === 0 ? qsTr("No plugins folder exists yet") : qsTr("Plugins are looked for in")
    }

    // A plugin that cannot be read: its experiment cannot be opened.
    function damaged() {
        return qsTr("This experiment cannot be opened: its plugin is damaged")
    }

    // The run is over for the window (it ended or was stopped) but the core may still be finishing it.
    function finished(busy, state) {
        return !busy && RunWords.outcome(state) !== ""
    }

    // Why an experiment cannot start, as one sentence; `blocker` is {code, detail: [..]}.
    function blocker(blocker, ended) {
        const detail = blocker.detail ?? []
        switch (blocker.code) {
        case "run-active":
            // `ended`: the run is over for the window (stopped, done) and the core still finishes it (safe, exports)
            return ended && detail[0] ? qsTr("Finishing the last run: %1").arg(detail[0]) : qsTr("A run is going: %1").arg(detail[0])
        case "not-safe":
            return qsTr("NOT safe: %1 may still be live").arg(detail[0])
        case "preparing":
            return qsTr("Plugin not prepared yet (first time only)")
        case "missing-role":
            return qsTr("%1 needs a channel").arg(detail[0])
        case "wrong-kind": {
            // the right kind, without methods the experiment calls (a list: a refusal's last item is its sentence), or
            // not one the channel plays (the kinds it does play: a list from a refusal, one name from a blocker)
            const lacking = typeof detail[3] === "object" ? Array.from(detail[3]) : []
            if (lacking.length > 0)
                return qsTr("The instrument for %1 lacks what the experiment needs: %2").arg(detail[0]).arg(lacking.join(", "))
            const played = typeof detail[2] === "object" ? Array.from(detail[2]).join(", ") : detail[2]
            return qsTr("%1 needs this kind of instrument: %2 (not %3)").arg(detail[0]).arg(detail[1]).arg(played)
        }
        case "not-connected":
            return qsTr("%1 is not connected").arg(detail[1])
        case "limits-incomplete":
            return qsTr("%1 has incomplete limits").arg(detail[0])
        case "no-limits":
            return qsTr("%1 has no limits").arg(detail[0])
        case "output-not-zero":
            return qsTr("%1 is at %2 V: bring outputs to zero first").arg(detail[0]).arg(Format.fixed(Number(detail[1]), 3))
        case "kept":
            return typeof detail[2] === "number"
                ? qsTr("%1 kept on at %2: zero it on the bench").arg(RunWords.keptName(detail[0])).arg(Format.reading(detail[2], detail[3] ?? ""))
                : qsTr("%1 is kept on: zero it on the bench").arg(RunWords.keptName(detail[0]))
        case "bench-busy":
            return qsTr("The bench is busy")
        case "worker-exited": {
            // the record's reason: the exit code, the process's last lines (empty when it said none), and what ran
            const ended = detail[2] === "analysis"
                ? qsTr("The analysis's process ended unexpectedly (exit code %1).").arg(detail[0])
                : qsTr("The experiment's process ended unexpectedly (exit code %1).").arg(detail[0])
            return detail[1] ? ended + " " + qsTr("Its last lines: %1").arg(detail[1]) : ended
        }
        case "worker-overdue":
            return qsTr("The experiment did not stop within %1 s and its process was killed.").arg(detail[0])
        case "unknown-experiment":
            return qsTr("This experiment is not there any more")
        case "closed":
            return qsTr("The project is closing")
        case "plugin-changing":
            return qsTr("%1 is being changed in Settings; try again when it is done").arg(detail[0])
        case "unavailable":
            return detail.length > 0 && detail[0] !== "" ? detail[0] : qsTr("Runs are not available")
        case "wrong-shape":
            return detail[1] === "list"
                ? qsTr("%1 is a list of channels in this experiment; the bench gives it one").arg(detail[0])
                : qsTr("%1 is one channel in this experiment; the bench gives it a list").arg(detail[0])
        case "list-too-short":
            return qsTr("%1 needs at least %2 channels; the bench gives %3").arg(detail[0]).arg(detail[2]).arg(detail[1])
        case "list-too-long":
            return qsTr("%1 takes at most %2 channels; the bench gives %3").arg(detail[0]).arg(detail[2]).arg(detail[1])
        case "unknown-channel": {
            const have = Array.from(detail[3] ?? [])
            return have.length > 0
                ? qsTr("%1 points at channel “%2” of %3, which has: %4").arg(detail[0]).arg(detail[1]).arg(detail[2]).arg(have.join(", "))
                : qsTr("%1 points at channel “%2” of %3, which has none").arg(detail[0]).arg(detail[1]).arg(detail[2])
        }
        case "role-driver":
            return qsTr("%1 points at %2, whose driver cannot be used: %3").arg(detail[0]).arg(detail[1])
                .arg(SettingsWords.problemText({ problemCode: String(detail[2] ?? ""), problemFacts: detail[3] ?? {} }))
        case "plugin-unusable":
        case "no-plugin":
        case "no-entry":
        case "many-entries":
            return SettingsWords.problemText({ problemCode: blocker.code, problemFacts: detail[0] ?? {} })
        case "lock-outdated":
        case "lock-missing":
        case "uv-missing":
        case "build-failed":
        case "build-timeout":
            return SettingsWords.envText(blocker.code, String(detail[0] ?? "")) // the core's refusal names no plugin: the cause and what to do, as Settings says it
        case "borrowed":
            return qsTr("The instruments are on loan from the bench: connect them there")
        case "instrument-in-run":
            return qsTr("%1 is in use by the run that is going").arg(detail[0])
        case "instrument-missing":
            return qsTr("%1 is not on this bench").arg(detail[0])
        case "instrument-absent":
            return qsTr("%1 is bound to %2, which this PC does not have").arg(detail[0]).arg(detail[1])
        case "instrument-not-connected":
            return qsTr("%1 is not connected").arg(detail[0])
        case "instrument-refused-run":
            return qsTr("%1 refused the run.").arg(detail[0]) + SettingsWords.toolSaid(String(detail[1] ?? ""), qsTr("The instrument"))
        case "parameter":
            return qsTr("A value is not valid.") + SettingsWords.toolSaid(String(detail[0] ?? ""), qsTr("The check"))
        case "picks":
            return qsTr("The channels chosen do not fit: see the form")
        case "interrupted-unsafe":
            return qsTr("Interrupted again and again while the run was being ended: the instruments may NOT be at their safe state")
        case "still-unsafe":
            return qsTr("The run is still being brought to its safe state and the instruments may NOT be safe")
        case "experiment-refused":
            return qsTr("The experiment refused to start.") + SettingsWords.toolSaid(String(detail[0] ?? ""), qsTr("The experiment"))
        case "save-folder":
            return qsTr("The run cannot be saved: no folder could be made in “%1”.").arg(detail[0]) + SettingsWords.toolSaid(String(detail[1] ?? ""), qsTr("The system"))
        case "save-record":
            return qsTr("The run cannot be saved.") + SettingsWords.toolSaid(String(detail[0] ?? ""), qsTr("The record"))
        case "save-inputs":
            return qsTr("The run cannot be saved: the input files could not be written in “%1”.").arg(detail[0]) + SettingsWords.toolSaid(String(detail[1] ?? ""), qsTr("The system"))
        case "record-closed":
            return qsTr("The run is not saved, or its record is already closed")
        case "notes-not-written":
            return qsTr("The notes could not be written: the record is closed")
        case "no-run":
            return qsTr("No run is going")
        default: {
            // a code nobody worded: the core's sentence, which a coded refusal gives last
            const last = detail.length > 0 ? detail[detail.length - 1] : ""
            return typeof last === "string" && last !== "" ? last : qsTr("Cannot start")
        }
        }
    }

    // The way out of a blocker: "bench" (the Bench section), "run" (the page of the run that goes),
    // "prepare" (build the plugin's environment) or "" (none).
    function blockerAction(blocker, ended) {
        switch (blocker.code) {
        case "not-safe":
        case "missing-role":
        case "wrong-kind":
        case "not-connected":
        case "limits-incomplete":
        case "no-limits":
        case "output-not-zero":
        case "kept":
        case "bench-busy":
            return "bench" // lint-ok: a code, not shown
        case "run-active":
            return ended ? "" : "run" // lint-ok: a code, not shown (a run that is over has nowhere to go to)
        case "preparing":
            return "prepare" // lint-ok: a code, not shown
        default:
            return ""
        }
    }

    // The tag of the experiment run last (the start screen's projects have their own "Last opened").
    function lastRun() {
        return qsTr("Last run")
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
        case "zero":
            return qsTr("All outputs to 0 V")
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
    function status(offer, now, ended) {
        if (offer.problem !== "")
            return { tone: "bad", text: qsTr("Not listed as an experiment"), action: "" }
        if (offer.preparing)
            return { tone: "busy", text: qsTr("Preparing plugin (first time only) · %1").arg(Format.elapsed(now - offer.since)), action: "cancel" } // lint-ok: cancel is a code, not shown
        const first = offer.blocker ?? {}
        if (first.code === undefined)
            return { tone: "ok", text: qsTr("Ready"), action: "" }
        return { tone: first.code === "not-safe" ? "bad" : "warn", text: blocker(first, ended), action: blockerAction(first, ended) }
    }

    // A refused action of the list, as one sentence.
    function refusal(action, code, detail, plugin) {
        switch (code) {
        case "not-found":
            return qsTr("That experiment is not there any more: refresh")
        case "unreadable":
            return damaged()
        case "plugin-changing":
            return qsTr("That plugin is being changed in Settings; try again when it is done")
        case "uv-missing":
        case "lock-outdated":
        case "lock-missing":
        case "build-failed":
        case "build-timeout":
            // the plugin by name and what to do, as Settings says it
            return qsTr("The plugin “%1” could not be prepared. %2").arg(plugin ?? "").arg(SettingsWords.envText(code, detail))
        default:
            return detail !== "" ? qsTr("Something went wrong: %1").arg(detail) : qsTr("Something went wrong")
        }
    }

    // Why a field's value is wrong, under the field; `problem` {code, detail: [..]} from `Run.problems`.
    function problem(problem) {
        const detail = problem.detail ?? []
        switch (problem.code) {
        case "empty":
            return qsTr("enter a value")
        case "not-a-number":
            return qsTr("not a number")
        case "not-an-integer":
            return qsTr("a whole number")
        case "below-min":
            return qsTr("at least %1").arg(Format.quantity(detail[0], detail[1] ?? ""))
        case "above-max":
            return qsTr("at most %1").arg(Format.quantity(detail[0], detail[1] ?? ""))
        case "not-a-choice":
            return qsTr("choose one of the list")
        case "unknown-parameter":
            return qsTr("not a parameter of this experiment")
        case "missing-file":
            return qsTr("choose a file")
        case "bad-name":
            return qsTr("the file name cannot be used")
        case "wrong-suffix":
        case "bad-suffix":
            return qsTr("must be a %1 file").arg(Array.from(detail).join(qsTr(" or ")))
        case "too-large":
        case "too-big":
            return qsTr("larger than %1 kB").arg(String(detail[0]))
        case "unreadable":
            return qsTr("cannot be read: %1").arg(String(detail[0] ?? ""))
        case "not-local":
            return qsTr("not a file on this computer")
        case "changed":
            return qsTr("changed on disk: read it again")
        case "confirm-problem":  // a field the plugin's summary refused: its own words
            return Array.from(detail).join(", ")
        default:
            return qsTr("not a valid value")
        }
    }

    // A chosen file's size, beside its name: "8 bytes", "2.5 kB", "1.2 MB".
    function fileSize(bytes) {
        if (bytes < 1024)
            return bytes === 1 ? qsTr("1 byte") : qsTr("%1 bytes").arg(String(bytes))
        if (bytes < 1024 * 1024)
            return qsTr("%1 kB").arg(Format.fixed(bytes / 1024, 1))
        return qsTr("%1 MB").arg(Format.fixed(bytes / 1024 / 1024, 1))
    }

    // The file dialog's filter line for the suffixes a file parameter takes: "Files (*.csv *.txt)".
    function fileFilter(suffixes) {
        return qsTr("Files (%1)").arg(Array.from(suffixes ?? []).map(s => "*" + s).join(" "))
    }

    // ---- the form's roles (Run.experiment.roles, Run.picks): channels, picks, at_end.

    // "lockin1 · ref": a channel ("instrument:channel") as people read it.
    function channelText(channel) {
        const at = String(channel ?? "").indexOf(":")
        return at < 0 ? String(channel ?? "") : qsTr("%1 · %2").arg(channel.slice(0, at)).arg(channel.slice(at + 1))
    }

    // The heading of a list role: "Sources (0 to 6)"; no largest count: "Sources (2 or more)".
    function listHeading(role) {
        const max = role.max ?? -1
        if (max < 0)
            return qsTr("%1 (%2 or more)").arg(role.label).arg(role.min)
        if (role.min === max)
            return qsTr("%1 (%2)").arg(role.label).arg(max)
        return qsTr("%1 (%2 to %3)").arg(role.label).arg(role.min).arg(max)
    }

    // The row that adds one more pick of a list role: "Add a DC source".
    function addPick(role) {
        return qsTr("Add a %1").arg(role.kindLabel)
    }

    // Under "Add a DC source" while the bench has no channel of the role left.
    function noFreeChannel() {
        return qsTr("No free channel.")
    }

    // The choice that leaves an optional role out.
    function noPick() {
        return qsTr("None")
    }

    function removePick() {
        return qsTr("Take off")
    }

    function atEnd() {
        return qsTr("At the end")
    }

    // How a pick ends: one of its channel's at_end values, "zero" or "keep".
    function atEndValue(code) {
        switch (code) {
        case "zero":
            return qsTr("Zero")
        case "keep":
            return qsTr("Keep on")
        default:
            return String(code)
        }
    }

    // A channel a run left on, on the bench: "kept on at 0.50 V".
    function keptAt(kept) {
        return (kept.unit ?? "") !== "" ? qsTr("kept on at %1 %2").arg(kept.value).arg(kept.unit) : qsTr("kept on at %1").arg(kept.value)
    }

    // The columns a run writes, under the form: "Writes: gate, X, Y".
    function writes(columns) {
        return qsTr("Writes: %1").arg(columns.map(item => item.label).join(", "))
    }

    // Why a role or one of its picks is wrong, under it; `issue` {code, detail} of `Run.problems`, `role` its
    // declaration (the counts). Setting codes ("below-min") are the parameters' words.
    function roleProblem(issue, role) {
        const detail = issue.detail ?? []
        switch (issue.code) {
        case "plugin":
            return String(detail[0] ?? "")
        case "not-on-bench":
            return detail.length > 0 ? qsTr("%1 is not on the bench").arg(Array.from(detail).map(channelText).join(", ")) : qsTr("not on the bench")
        case "used-twice":
            return qsTr("this channel is already used")
        case "too-few":
            return qsTr("pick at least %1").arg(role.min)
        case "too-many":
            return qsTr("pick at most %1").arg(role.max)
        case "bad-at-end":
            return qsTr("this channel cannot end that way")
        case "not-picked":
        case "no-bench-channel":
            return qsTr("choose a channel")
        default:
            return problem(issue)
        }
    }

    // A pick slot refused, one sentence (`pageRefusal` hands the role slots here).
    function pickRefusal(code, detail) {
        switch (code) {
        case "not-on-bench":
            return qsTr("%1 is not on the bench").arg(channelText(listOf(detail)[0]))
        case "full":
            return qsTr("That instrument has its channel already")
        case "not-optional":
            return qsTr("That instrument cannot be left out")
        case "bad-at-end":
            return qsTr("That channel cannot end that way")
        case "locked":
            return qsTr("The form cannot be changed while a run goes")
        default:
            return qsTr("Something went wrong inside NanoApp")
        }
    }

    // The label of parameter `name` among the declared `parameters`.
    function labelOf(parameters, name) {
        return (parameters ?? []).find(item => item.name === name)?.label ?? name
    }

    // The line under Start: why it is off, one sentence; `blocker` {code, detail: [..]}.
    function startLine(blocker, parameters, ended) {
        const detail = blocker.detail ?? []
        switch (blocker.code) {
        case "field":
            return qsTr("%1 is not valid").arg(labelOf(parameters, detail[0]))
        case "refused":
            return detail.length > 0 && detail[0] !== "" ? detail[0] : qsTr("Cannot start")
        case "no-experiment":
            return qsTr("No experiment is open")
        case "no-bench":
            return qsTr("The bench is not open")
        case "confirm-failed":
            return qsTr("The summary could not be made: %1").arg(detail[0])
        case "confirm-error":
            return qsTr("The summary stopped with an error: %1").arg(detail[1] !== "" && detail[1] !== undefined ? detail[1] : detail[0])
        case "confirm-problem": {
            // {field, messages} from a refused Start; a hold at the turn gives the messages alone
            const found = (detail ?? []).map(item => typeof item === "string" ? item
                : (item.field !== "" ? labelOf(parameters, item.field) + ": " : "") + (item.messages ?? []).join(", "))
            return qsTr("The summary was refused: %1").arg(found.join("; "))
        }
        case "confirm-changed":
            return qsTr("What it would run changed since it was queued")
        case "confirming":
            return qsTr("A summary is already waiting for your answer")
        case "stale":
            return qsTr("The form changed while the summary was made: start again")
        case "no-confirmation":
            return qsTr("There is no summary to confirm")
        default:
            return ExperimentWords.blocker(blocker, ended)
        }
    }

    // The way out of the line under Start: as the list's, and "zero" for outputs that are not at zero.
    function startAction(blocker, ended) {
        return blocker.code === "output-not-zero" ? "zero" : blockerAction(blocker, ended) // lint-ok: a code, not shown
    }

    // A detail of `Run.refused` as a list: the JSON text of one (a blocker's), else the text alone in a list.
    function listFrom(text) {
        try {
            const found = JSON.parse(text)
            if (Array.isArray(found))
                return found
        } catch (error) {
            // a sentence or a name, not JSON
        }
        return [text]
    }

    // The start refused, with its cause: what the red message says (and the line under Start, when it is the same).
    function couldNotStart(cause) {
        return qsTr("Could not start: %1").arg(cause)
    }
    // A refusal of the page, as one sentence; `action` the slot refused, `detail` the text `Run.refused` gave.
    function pageRefusal(action, code, detail, parameters) {
        // a Stop, Pause or Resume that finds the run over (it ended as the key was pressed): nothing to say
        if (["stop", "pause", "resume"].includes(action) && code === "no-run") // lint-ok: codes, not shown
            return ""
        if (action === "start" || action === "confirmStart") {
            const list = listFrom(detail)
            switch (code) {
            case "run-active":
                return qsTr("Could not start: a run is going")
            case "internal":
                return qsTr("Could not start: something went wrong inside NanoApp")
            default:
                return couldNotStart(startLine({ code: code, detail: list }, parameters))
            }
        }
        if (["export", "showFolder", "copyDetails"].includes(action) && code !== "locked")  // lint-ok: actions, not shown
            return RunWords.refusal(action, code, listOf(detail).join(" "))
        if (["addPick", "removePick", "movePick", "setPickChannel", "setPickSetting", "setPickAtEnd"].includes(action)) // lint-ok: actions, not shown
            return pickRefusal(code, detail)
        if (code === "locked")
            return qsTr("The form cannot be changed while a run goes")
        return qsTr("Something went wrong inside NanoApp")
    }

    // "vds = 0.2 V" for each parameter that differs, one entry of the queue.
    function differs(list) {
        return list.map(item => qsTr("%1 = %2").arg(item.name).arg(Format.quantity(item.text, item.unit))).join(" · ")
    }

    // A detail from a signal as a JS array (a list from a signal is a list-like object, not always an array).
    function listOf(detail) {
        return Array.isArray(detail) ? detail
            : detail !== null && typeof detail === "object" && detail.length !== undefined ? Array.from(detail)
            : [String(detail ?? "")]
    }

    // The problems of a series (`Queue.seriesPreview().problem.code`, or a refusal of `addSeries`).
    readonly property var seriesCodes: [
        "empty", "not-a-number", "bad-range", "step-zero", "step-away", "too-many", // lint-ok: codes, not shown
        "not-an-integer", "below-min", "above-max", "not-a-choice", "not-numeric", "unknown-parameter" // lint-ok: codes, not shown
    ]

    // What is wrong with the series as typed, one sentence; `problem` {code, detail: [..]}.
    function seriesProblem(problem, parameters) {
        const detail = listOf(problem.detail)
        const unit = String(detail[2] ?? "")
        switch (problem.code) {
        case "empty":
            return qsTr("Type a list (0.1, 0.2, 0.5) or a range (0.1:0.5:0.1)")
        case "not-a-number":
            return qsTr("\u201c%1\u201d is not a number").arg(detail[0])
        case "bad-range":
            return qsTr("A range is three numbers, from:to:step, for example 0.1:0.5:0.1")
        case "step-zero":
            return qsTr("The step cannot be zero")
        case "step-away":
            return qsTr("The step goes away from the end of the range")
        case "too-many":
            return qsTr("That makes %1 runs: too many for one series").arg(detail[0])
        case "not-an-integer":
            return qsTr("%1 is not a whole number").arg(detail[0])
        case "below-min":
            return qsTr("%1 is below the lowest value, %2").arg(Format.quantity(detail[0], unit)).arg(Format.quantity(detail[1], unit))
        case "above-max":
            return qsTr("%1 is above the highest value, %2").arg(Format.quantity(detail[0], unit)).arg(Format.quantity(detail[1], unit))
        case "not-a-choice":
            return qsTr("%1 is not one of: %2").arg(Format.quantity(detail[0], unit))
                .arg(listOf(detail[1]).map(choice => Format.quantity(choice, unit)).join(", "))
        case "not-numeric":
            return qsTr("%1 is not a number parameter").arg(labelOf(parameters, detail[0]))
        case "unknown-parameter":
            return qsTr("%1 is not a parameter of this experiment").arg(detail[0])
        case "no-experiment":
            return qsTr("No experiment is open")
        case "no-bench":
            return qsTr("The bench is not open")
        default:
            return problem.code === "internal" ? qsTr("Something went wrong inside NanoApp") : qsTr("Not a valid series")
        }
    }

    // The line under the values of the series dialog: the problem, or "That makes 5 runs: 0.1, 0.2, ...";
    // `preview` is what `Queue.seriesPreview` answered ({count, values, problem}).
    function seriesText(preview, parameters) {
        if (preview.problem !== undefined && preview.problem.code !== undefined)
            return seriesProblem(preview.problem, parameters)
        const values = listOf(preview.values).join(", ")
        const more = preview.count > listOf(preview.values).length ? qsTr("%1, …").arg(values) : values
        return preview.count === 1 ? qsTr("That makes one run: %1").arg(more) : qsTr("That makes %1 runs: %2").arg(preview.count).arg(more)
    }

    // refusal of a queue action, one sentence; `detail` is a list or a text.
    function queueRefusal(action, code, detail, parameters) {
        const list = listOf(detail)
        if (action === "addSeries" && seriesCodes.includes(code))
            return qsTr("Could not add the series: %1").arg(seriesProblem({ code: code, detail: list }, parameters))
        if (action === "add" || action === "addSeries") {
            switch (code) {
            case "leaving":
                return qsTr("Could not add to the queue: the project is being left")
            case "internal":
                return qsTr("Could not add to the queue: something went wrong inside NanoApp")
            default:
                return qsTr("Could not add to the queue: %1").arg(startLine({ code: code, detail: list }, parameters))
            }
        }
        switch (code) {
        case "not-found":
            return qsTr("That entry is not in the queue any more")
        case "no-bench":
            return qsTr("The bench is not open")
        case "leaving":
            return qsTr("The project is being left: the queue cannot change")
        case "locked":
            return qsTr("Cannot edit while a run goes: the form is locked")
        case "entry-lost":
            return qsTr("The entry could not be put back into the queue and is lost")
        case "unknown-experiment":
            return qsTr("This experiment is not there any more")
        case "unavailable":
            return list[0]
        case "internal":
            return qsTr("Something went wrong inside NanoApp")
        default:
            if (action === "run")
                return qsTr("Could not run the queue: %1").arg(startLine({ code: code, detail: list }, parameters))
            if (action === "proceed")
                return qsTr("Could not continue: %1").arg(startLine({ code: code, detail: list }, parameters))
            return qsTr("Something went wrong inside NanoApp")
        }
    }

    // "Run 2 of 5", header and status line, while the queue goes.
    function queuePosition(position, total) {
        return qsTr("Run %1 of %2").arg(position).arg(total)
    }

    // The status line while the queue is on: which run, then the run's own state.
    function queueStatus(position, total, runText) {
        const place = queuePosition(position, total)
        return runText !== "" ? qsTr("%1 · %2").arg(place).arg(runText) : place
    }

    // The tone of a hold line: red where outputs may be live or the run failed, amber where the queue
    // only waits for the user ("danger" or "warning", by the hold's code).
    function heldTone(code) {
        return code === "not-safe" || code === "failed" ? "danger" : "warning" // lint-ok: name or a tone code, not shown
    }
    // "Continue" is the main button only where going on is the sure next step; elsewhere the core decides.
    function heldContinueVariant(code) {
        return code === "stopped" || code === "point" ? "accent" : "plain" // lint-ok: name or a variant code, not shown
    }

    // Why the queue waits for "Continue"; `held` is `Queue.held` ({code, sentence, blockers, problems,
    // notSafe}, only what the hold has).
    function heldText(held, parameters) {
        switch (held.code) {
        case "stopped":
            return qsTr("Stopped by you")
        case "failed":
            return qsTr("Failed: %1").arg(held.sentence ?? "")
        case "refused":
            // a summary that changed is no failure to start: it stands as its own sentence
            if (held.confirm?.code === "confirm-changed" && (held.blockers ?? []).length === 0 && Object.keys(held.problems ?? {}).length === 0)
                return startLine(held.confirm, parameters)
            return qsTr("Cannot start: %1").arg(heldCause(held, parameters))
        case "not-safe":
            return blocker({ code: "not-safe", detail: [(held.notSafe ?? []).join(", ")] }) // lint-ok: a code, not shown
        case "point":
            return qsTr("Held here, as you asked")
        default:
            return ""
        }
    }

    // What stopped a queued run from starting: the blocker, else the first wrong field, else the summary
    // (`held.confirm`, worded from its code), else the core's sentence.
    function heldCause(held, parameters) {
        const blockers = held.blockers ?? []
        if (blockers.length > 0)
            return startLine(blockers[0], parameters)
        const names = Object.keys(held.problems ?? {})
        if (names.length > 0)
            return qsTr("%1: %2").arg(labelOf(parameters, names[0])).arg(problem(held.problems[names[0]]))
        if (held.refusal?.code !== undefined)
            return startLine(held.refusal, parameters)
        if (held.confirm?.code !== undefined)
            return startLine(held.confirm, parameters)
        return held.sentence ?? qsTr("Cannot start")
    }

    // The lines a `confirm-changed` hold differs by, to tell it in full: "Was: <line>" and "Now: <line>" for the
    // lines only one of the two summaries has, in pairs, at most 6, then "and %n more". `held` is `Queue.held`;
    // nothing for any other hold.
    function changedLines(held) {
        const detail = held.confirm?.detail ?? []
        if (held.confirm?.code !== "confirm-changed" || detail.length < 2)
            return []
        const was = detail[0].filter(line => !detail[1].includes(line))
        const now = detail[1].filter(line => !detail[0].includes(line))
        const all = []
        for (let i = 0; i < Math.max(was.length, now.length); i++) {
            if (i < was.length)
                all.push(qsTr("Was: %1").arg(was[i]))
            if (i < now.length)
                all.push(qsTr("Now: %1").arg(now[i]))
        }
        const shown = all.slice(0, 6)
        if (all.length > shown.length)
            shown.push(qsTr("and %n more", "", all.length - shown.length))
        return shown
    }

    // Leaving the project while a run goes or entries wait (`Run.leaveFacts`, `leaveReason`).
    function leaveRun(title) {
        return qsTr("A run is going: %1. Stop it and leave?").arg(title)
    }

    function leaveQueue(count) {
        return qsTr("%n run(s) are waiting in the queue and will be dropped.", "", count)
    }

    function leaveQueueOn() {
        return qsTr("The queue is on; leaving switches it off.")
    }

    // Channels a run left on (`Run.leaveFacts.kept`): leaving closes the bench, which brings every output to zero.
    function leaveKept(count) {
        return qsTr("%n channel(s) are kept on by a run. Leaving brings them to zero.", "", count)
    }

    // One of them, as the bench words it: "gate kept on at 1.200 V" (`item` from `Bench.kept`, its value already text).
    function leaveKeptRow(item) {
        const name = RunWords.keptName(item.role)
        return item.value !== "\u2013" ? qsTr("%1 kept on at %2").arg(name).arg(item.unit !== "" ? item.value + " " + item.unit : item.value)
            : qsTr("%1 kept on").arg(name)
    }

    // The summary of Before this run when the plugin gave no lines.
    function nothingToConfirm() {
        return qsTr("Nothing to confirm")
    }

    // What "Leave anyway" will do: while stopping it ends the program; once stuck (that did not work) it closes the project regardless.
    function leaveForce(stuck) {
        return stuck ? qsTr("Leave anyway closes the project without waiting; the program and the instruments may be left as they are.")
            : qsTr("Leave anyway ends the run's program; the instruments may be left as they are.")
    }

    // A Git job is changing a plugin while the window is being closed (`Run.leaveFacts.changing`).
    function leaveChanging(plugin) {
        return qsTr("A plugin is being changed: %1. Quitting now stops the job and leaves it unfinished.").arg(plugin)
    }
    function leaveConfirm(running, changing) {
        return running ? qsTr("Stop and leave") : changing ? qsTr("Quit anyway") : qsTr("Leave")
    }

    function leaveReason(code) {
        return code === "abandon-failed" ? qsTr("The run's program would not end.") : ""
    }

    // What the forced way out left behind (`refused("leaveAnyway", "abandoned", ...)`).
    function leftRun(title) {
        return qsTr("The project was closed and the run %1 was abandoned.").arg(title)
    }

    function leftWorkers(count) {
        return qsTr("%n program(s) of the run may still be alive.", "", count)
    }

    function leftInstruments(names) {
        return qsTr("Instruments lent to the run and not given back: %1.").arg(names.join(", "))
    }
}
