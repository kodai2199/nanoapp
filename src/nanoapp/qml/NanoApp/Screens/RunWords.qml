pragma Singleton
import QtQuick
import NanoApp.Bridge

// The words of the runs: what the Runs bridge says in codes (an ending, a tag, a refusal), as the words people
// read. One word per state, wherever it is shown. `logText` words a core log line from its key.
QtObject {
    function ending(code) {
        switch (code) {
        case "done":
            return qsTr("Done")
        case "stopped":
            return qsTr("Stopped")
        case "failed":
            return qsTr("Failed")
        case "interrupted":
            return qsTr("Interrupted")
        case "running":
            return qsTr("Running")
        default:
            return ""
        }
    }

    // The tag of a run that ended with an output still live: "Failed · NOT safe".
    function endingNotSafe(code) {
        return qsTr("%1 · NOT safe").arg(ending(code))
    }

    // A run that goes, in one word: what the header's tag and the status line say (the bridge's `state`).
    function going(code) {
        switch (code) {
        case "starting":
            return qsTr("Starting")
        case "running":
            return qsTr("Running")
        case "paused":
            return qsTr("Paused")
        case "stopping":
            return qsTr("Stopping")
        case "making safe":
            return qsTr("Bringing instruments safe")
        default:
            return ""
        }
    }

    // The ending a run's last `state` says (the core's "aborted" is "stopped"): what `ending` takes.
    function outcome(state) {
        return state === "done" ? "done" : state === "aborted" ? "stopped" : state === "failed" ? "failed" : ""  // lint-ok: codes, not shown
    }

    // What the window title starts with while a run or the queue goes ("" otherwise): the queue holds,
    // the run is paused, queue run n of m (also between two runs), a run on its own. `held` is
    // `Queue.held`, `state` is `Run.state`, `busy` `Run.busy`, the rest the Queue's.
    function titlePrefix(held, state, busy, queueOn, position, total) {
        if (held.code !== undefined)
            return qsTr("Held · ")
        if (state === "paused")
            return qsTr("Paused · ")
        if (queueOn && position > 0)
            return qsTr("Run %1 of %2 · ").arg(position).arg(total)
        if (busy)
            return qsTr("Running · ")
        return ""
    }

    // What the status line says of a run that goes, on every section ("" when nothing goes).
    function statusText(state, elapsed) {
        switch (state) {
        case "starting":
            return qsTr("Starting…")
        case "running":
            return qsTr("Running %1").arg(Format.duration(elapsed))
        case "paused":
            return qsTr("Paused")
        case "stopping":
            return qsTr("Stopping…")
        case "making safe":
            return qsTr("Bringing instruments safe…")
        default:
            return ""
        }
    }

    // "CSV, PNG": the formats a run was exported as (`exported`: {kind, name, path} each).
    function exportedKinds(exported) {
        const word = kind => kind === "csv" ? "CSV" : kind === "png" ? "PNG" : kind === "feather" ? "Feather" : kind  // lint-ok: file kinds
        return exported.map(item => word(item.kind)).filter((kind, index, all) => all.indexOf(kind) === index).join(", ")
    }

    // "CSV and PNG": the formats a run was saved as, for "saved as CSV and PNG".
    function savedAs(exported) {
        const kinds = exportedKinds(exported).split(", ").filter(kind => kind !== "")
        if (kinds.length === 0)
            return ""
        const text = kinds.length < 2 ? kinds[0] : qsTr("%1 and %2").arg(kinds.slice(0, -1).join(", ")).arg(kinds[kinds.length - 1])
        return qsTr("saved as %1").arg(text)
    }

    // What an ending says of the outputs: they are at zero, are not, or nobody wrote it down.
    function outputsText(safe) {
        return safe === true ? qsTr("outputs at zero") : safe === false ? qsTr("NOT safe") : qsTr("safety not recorded")
    }

    function pointsSaved(count) {
        return qsTr("%n point(s) saved", "", count)
    }

    // A held run's outputs stay where they are: "Paused · gate at 3.000 V, drain at 0.100 V" (`rows`: role, value, unit).
    function pausedText(rows) {
        return qsTr("Paused · %1").arg(rows.map(row => qsTr("%1 at %2 %3").arg(row.role).arg(row.value).arg(row.unit)).join(", "))
    }
    function goingTone(code) {
        return code === "running" || code === "starting" ? "accent" : "warning"  // lint-ok: a name or a tone code, not shown
    }

    // The tone of the tag that carries an ending (AppRunRow and AppResultLine pick their own from the code).
    function endingTone(code) {
        return code === "done" ? "success" : code === "stopped" || code === "interrupted" ? "warning"  // lint-ok: a name or a tone code, not shown
            : code === "running" ? "accent" : "danger"  // lint-ok: a name or a tone code, not shown
    }

    // The tone AppResultLine draws an ending in.
    function resultTone(code) {
        return code === "done" ? "done" : code === "failed" ? "failed" : "stopped"  // lint-ok: a name or a tone code, not shown
    }

    function tag(code) {
        switch (code) {
        case "not-safe":
            return qsTr("NOT safe")
        case "simulated":
            return qsTr("Simulated")
        case "no-limits":
            return qsTr("No limits")
        default:
            return ""
        }
    }

    function tagTone(code) {
        return code === "not-safe" ? "danger" : code === "no-limits" ? "warning" : "neutral"  // lint-ok: a name or a tone code, not shown
    }

    // The tags of a row or of an opened run, as AppRunRow takes them: NOT safe first, a run that is going
    // as a tag of its own (its ending has no word yet); `state` is `Run.state`: a paused run says "Paused".
    function tags(item, state) {
        const found = []
        for (const code of item.tags)
            found.push({ text: tag(code), tone: tagTone(code) })
        if (item.ending === "running")
            found.push({ text: state === "paused" ? going("paused") : ending("running"), tone: "accent" })  // lint-ok: a name or a tone code, not shown
        return found
    }

    // "Ids against Vg", "Ids, Ig against Vg": a plot named by the columns it draws (one name, or a list)
    // and the one it is drawn against.
    function plotTitle(ys, x) {
        const list = [].concat(ys)
        if (list.length === 0)
            return ""
        const names = list.reduce((joined, name) => qsTr("%1, %2").arg(joined).arg(name))
        return qsTr("%1 against %2").arg(names).arg(x)
    }
    // The curve of a family that holds the values past the 24th.
    readonly property string othersText: qsTr("Others")

    // "R against gate and bias": a map, named by what it shows and the two it is drawn over.
    function mapTitle(z, x, y) {
        return qsTr("%1 against %2 and %3").arg(z).arg(x).arg(y)
    }

    function pointsText(count) {
        return qsTr("%n point(s)", "", count)
    }

    function runsText(count) {
        return qsTr("%n run(s)", "", count)
    }

    function safeText(safe) {
        return safe === true ? qsTr("safe") : safe === false ? qsTr("NOT safe") : qsTr("safety not recorded")
    }

    // A refusal names what was refused and why, in one sentence.
    function verb(action) {
        switch (action) {
        case "open":
            return qsTr("open the run")
        case "reload":
            return qsTr("read the runs")
        case "setNotes":
            return qsTr("save the notes")
        case "export":
            return qsTr("export the run")
        case "exportList":
            return qsTr("export the list")
        case "compare":
            return qsTr("compare the runs")
        case "exportPng":
        case "exportCsv":
            return qsTr("export the comparison")
        case "show":
            return qsTr("show it in the file manager")
        case "trash":
            return qsTr("move the run to the trash")
        case "useParameters":
            return qsTr("use the parameters of the run")
        case "showFolder":
            return qsTr("show it in the file manager")
        case "copyDetails":
            return qsTr("copy the details")
        case "edit":
            return qsTr("save the details")
        case "move":
            return qsTr("move the runs")
        default:
            return qsTr("do that")
        }
    }

    function reason(code, detail) {
        switch (code) {
        case "not-found":
            return qsTr("it is not in this project any more")
        case "unreadable":
            return qsTr("its record cannot be read")
        case "other-format":
            return qsTr("it was written by another development version of NanoApp")
        case "in-run":
            return qsTr("it is still being measured")
        case "no-run":
            return qsTr("there is no run to do it for")
        case "no-trash":
            return detail !== "" ? qsTr("this computer has no trash (%1)").arg(detail) : qsTr("this computer has no trash")
        case "not-writable":
            return qsTr("the folder cannot be written to")
        case "os-error":
            return detail !== "" ? qsTr("the system said: %1").arg(detail) : qsTr("the system refused")
        case "invalid":
            // Compare says what it lacked in `detail`; the export formats say nothing
            return detail === "fewer than two runs" ? qsTr("at least two runs are needed")
                : detail === "nothing compared" ? qsTr("no runs are compared yet")
                : qsTr("that format is not known")
        case "not-here":
            return qsTr("this project does not offer its experiment")
        case "no-inputs":
            return qsTr("a run it read is gone")
        case "nothing-shared":
            return qsTr("these runs have no plot in common")
        case "still-recording":
            return detail !== "" ? qsTr("run %1 is still being recorded; compare it once it has finished").arg(detail)
                : qsTr("a run is still being recorded; compare it once it has finished")
        case "busy":
            return qsTr("it is being written")
        default:
            return qsTr("something went wrong inside NanoApp")
        }
    }

    // What the sheet of a change says under its fields when `edit` or `move` is refused: a sentence for each code.
    function tidyReason(action, code, detail) {
        switch (code) {
        case "not-found":
            return qsTr("The run is not in the list any more.")
        case "in-run":
            return qsTr("A run is going: it cannot be changed until it ends.")
        case "unreadable":
            return qsTr("The record of the run cannot be read.")
        case "other-format":
            return qsTr("The run was written by another development version of NanoApp.")
        case "not-writable":
            return qsTr("The folder cannot be written to.")
        case "os-error":
            return detail !== "" ? qsTr("The system said: %1").arg(detail) : qsTr("The system refused.")
        case "invalid":
            return action === "edit" ? qsTr("Name and Sample are one line of at most 80 characters.")
                : qsTr("That name cannot be used for a project.")
        case "same-project":
            return qsTr("The run is already in that project.")
        case "not-a-project":
            return qsTr("That project is not there any more.")
        case "exists":
            return qsTr("There is already a project called “%1”.").arg(detail)
        case "empty-name":
            return qsTr("Give the project a name.")
        case "separator":
            return qsTr("A project name cannot hold a slash or a backslash.")
        case "not-here":
            return qsTr("This project does not offer the experiment of that run.")
        default:
            return qsTr("Something went wrong inside NanoApp.")
        }
    }

    // A switch parameter's value, as a person reads it.
    function yesNo(on) {
        return on ? qsTr("yes") : qsTr("no")
    }

    // One note of a comparison (a plot the core left out, `Compare.notes` item): its sentence, in the
    // language of the window when the core gave the facts, else the core's own sentence.
    function compareNote(note) {
        if (!note.parts || note.parts.length === 0)
            return note.text
        const quantities = note.parts.map(part => qsTr("%1 in %2 and in %3").arg(part.name)
            .arg(part.a !== "" ? part.a : qsTr("no unit")).arg(part.b !== "" ? part.b : qsTr("no unit")))
        return qsTr("Plot %1 against %2 left out: not the same quantity (%3).").arg(note.y).arg(note.x).arg(quantities.join("; "))
    }

    function refusal(action, code, detail) {
        return qsTr("Could not %1: %2.").arg(verb(action)).arg(reason(code, detail))
    }

    // The label of one fact of a failure (`Run.result.errorFacts`); a code nobody named shows as it is.
    function factLabel(code) {
        switch (code) {
        case "type": return qsTr("Error")
        case "message": return qsTr("Message")
        case "file": return qsTr("File")
        case "line": return qsTr("Line")
        case "time": return qsTr("Time")
        case "exit_code": return qsTr("Exit code")
        default: return code
        }
    }
    // A time is shown as the log card shows times, not as ISO text.
    function factValue(code, value) {
        return code === "time" ? (Format.clock(value, Language.language) || value) : value
    }

    // What a kept channel is called: its role as the bench names it ("Gate", "Sources 1"), never the binding name.
    function keptName(role) {
        return BenchWords.roleNameOf(Bench.roles, String(role))
    }

    // "gate kept on at 1.200 V" (a value the instrument would not tell: "gate kept on").
    function keptText(role, value, unit, midLine) {
        const name = keptName(role)
        const mid = midLine === true
        // Italian says "Canale gate ..." at a line start and "canale gate ..." after a "·" or a ","
        const withValue = typeof value === "number" && isFinite(value)
        if (withValue)
            return (mid ? qsTr("%1 kept on at %2", "in the middle of a line") : qsTr("%1 kept on at %2")).arg(name).arg(Format.reading(value, unit ?? ""))
        return (mid ? qsTr("%1 kept on", "in the middle of a line") : qsTr("%1 kept on")).arg(name)
    }

    // An instrument that stopped answering, in the app's language: its name and why (the cause's own code and facts).
    function lostText(facts) {
        return qsTr("%1 stopped answering: %2").arg(facts.name).arg(SettingsWords.problemText({ problem: facts.reason, problemCode: facts.reasonCode, problemFacts: facts.reasonFacts }))
    }

    // What a run did not bring to its safe state, one item: a driver's own words (`driver-said`, with the
    // `role`, the `where` and the `detail` they came with) are labelled as the plugin's; any other is its sentence.
    function notSafeText(code, facts, sentence) {
        if (code !== "driver-said" || (facts?.detail ?? "") === "")
            return sentence ?? ""
        const said = SettingsWords.problemText({ problem: sentence, problemCode: code, problemFacts: facts })
        return (facts.role ?? "") !== "" ? qsTr("%1 (%2): %3").arg(facts.role).arg(facts.where ?? "").arg(said) : qsTr("%1: %2").arg(facts.where ?? "").arg(said)
    }

    // Why a run failed or was refused, in the app's language: the words of the run's or record's `code` and `facts`
    // (a lost instrument; a worker's own code; `facts.detail` is what a refusal of the core knows), else `sentence`,
    // as the core or the record says it (a record from before the code, or a code nobody worded).
    function reasonText(code, facts, sentence) {
        if ((code ?? "") === "")
            return sentence ?? ""
        if (code === "stopped-answering" && facts?.name !== undefined && facts?.reason !== undefined)
            return lostText(facts)
        // `facts.detail` comes through the bridge as a Qt list inside a Qt map: array-like, but `Array.isArray` says no
        if (typeof facts?.detail?.length !== "number")
            return SettingsWords.problemText({ problem: sentence ?? "", problemCode: code, problemFacts: facts ?? {} })
        const detail = Array.from(facts.detail)
        return ExperimentWords.blocker({ code: code, detail: detail.concat([sentence ?? ""]) }, false)
    }

    // A core log line in the app's language: the words of its `key` and `args` (the line's facts), else `text`, the
    // line as written (a line without a key, a key nobody worded, facts that do not fit).
    function logText(key, args, text) {
        const facts = args ?? {}
        switch (key ?? "") {
        case "state": {
            const word = ending(outcome(facts.state)) || going(facts.state)
            return word !== "" ? qsTr("State: %1").arg(word.charAt(0).toLowerCase() + word.slice(1)) : text
        }
        case "outputs-zeroed":
            if (typeof facts.outputs?.map !== "function")
                return text
            return qsTr("Outputs brought to zero: %1").arg(facts.outputs.map(item => keptName(item.name) + " " + Format.reading(item.value, item.unit ?? "")).join(", "))
        case "kept-on":
            return facts.name !== undefined ? keptText(facts.name, facts.value, facts.unit) : text
        case "restarted":
            return facts.name !== undefined ? qsTr("%1 was started again and reconnected").arg(facts.name) : text
        case "safe":
            return facts.name !== undefined ? qsTr("%1 is at its safe state").arg(facts.name) : text
        case "not-safe":
            return facts.name !== undefined && facts.problem !== undefined ? qsTr("%1: could not be brought to its safe state: %2").arg(facts.name).arg(notSafeText(facts.problemCode, facts.problemFacts, facts.problem)) : text
        case "stopped-answering":
            return facts.name !== undefined && facts.reason !== undefined ? lostText(facts) : text
        case "run-error":
            return reasonText(facts.code, facts.facts, text)
        case "not-declared": // a plugin's warning, before the run exists
            return facts.plugin !== undefined ? SettingsWords.problemText({ problem: text, problemCode: key, problemFacts: facts }) : text
        case "no-limits":
            return qsTr("The user accepted a run without limits and takes responsibility for any damage.")
        case "layout-again":
            return qsTr("The experiment sent a layout again, or after its first point: ignored, the columns stay as they were.")
        case "ctrl-c-held":
            return qsTr("Ctrl+C was pressed again while the instruments were being made safe; it was held back until they were.")
        case "stop-overdue":
            return typeof facts.seconds === "number" ? qsTr("The experiment did not stop within %1 s; its process is killed.").arg(facts.seconds) : text
        case "interrupted":
            return qsTr("The run was interrupted: the app stopped before it ended. Its points up to then are kept.")
        case "older-lines":
            return qsTr("Older lines are in the log file only.")
        default:
            return text
        }
    }

    // The channels a run left on (`Run.result.kept`), as the result line says them; `midLine` when the line
    // has something before them (the later ones always follow a comma).
    function keptList(kept, midLine) {
        return (kept ?? []).map((item, i) => keptText(item.role, item.value, item.unit, midLine === true || i > 0)).join(", ")
    }

    // Channels meant to stay on (`Run.result.keptZeroed`) that the ending brought to zero instead, for the result line.
    function keptZeroed(roles) {
        return qsTr("%1 not kept on, brought to zero").arg(roles.join(", "))
    }

    // What a finished action says (nothing for the ones that show themselves).
    function done(action, detail) {
        return action === "export" || action === "exportList" || action === "exportPng" || action === "exportCsv"
            ? qsTr("Exported: %1").arg(Format.fileName(detail)) : ""
    }

    // The Runs list's Parameters column: every value of a run, compact: "Vds 0.1 V · Vg −20…20 V, step 0.5".
    // `values` are the row's `{name, value, unit}`; the label of each is the experiment's declared one in
    // the app's language (`offers` are what `Experiments.offers` gives; the experiment is found by its
    // name), else the name. A start, stop and step with one stem ("vg_start", "vg_stop", "step") read as
    // one sweep, labelled by the stem.
    function parameterSummary(values, offers, experiment) {
        return parameterParts(values, offers, experiment).join(" · ")
    }

    // The same, one entry each (a sweep is one): the chips of the Overview's Experiments card.
    function parameterParts(values, offers, experiment) {
        if (!values || values.length === 0)
            return []
        const offer = (offers ?? []).find(item => item.name === experiment)
        const labels = {}
        for (const declared of offer?.parameters ?? [])
            labels[declared.name] = declared.label
        const by = {}
        for (const item of values)
            by[item.name] = item
        const ends = [["_start", "_stop"], ["_from", "_to"], ["_start", "_end"], ["start", "stop"]] // lint-ok: parameter name endings, not shown
        const used = {}
        const parts = []
        const unit = item => item.unit === "" ? "" : " " + item.unit
        for (const item of values) {
            if (used[item.name])
                continue
            let sweep = null
            for (const [first, last] of ends) {
                if (!item.name.endsWith(first))
                    continue
                const stem = item.name.slice(0, item.name.length - first.length)
                const stop = by[stem + last]
                const step = by[stem + "_step"] ?? by["step"] // lint-ok: parameter name, not shown
                if (stop && step && !used[stop.name] && !used[step.name]) {
                    sweep = { stem, stop, step }
                    break
                }
            }
            used[item.name] = true
            if (sweep) {
                used[sweep.stop.name] = true
                used[sweep.step.name] = true
                const stem = sweep.stem === "" ? qsTr("Sweep") : sweep.stem.charAt(0).toUpperCase() + sweep.stem.slice(1)
                const alike = sweep.stop.unit === item.unit && sweep.step.unit === item.unit
                // one unit for all three, unless each took its own prefix (1 Hz…1 kHz, step 100 Hz)
                parts.push(alike
                    ? qsTr("%1 %2…%3%4, step %5").arg(stem).arg(Format.minus(item.value)).arg(Format.minus(sweep.stop.value))
                        .arg(unit(item)).arg(Format.minus(sweep.step.value))
                    : qsTr("%1 %2…%3, step %4").arg(stem).arg(Format.minus(item.value) + unit(item))
                        .arg(Format.minus(sweep.stop.value) + unit(sweep.stop)).arg(Format.minus(sweep.step.value) + unit(sweep.step)))
            } else {
                const value = item.boolean === true ? yesNo(item.value === "true") : Format.minus(item.value)
                parts.push((item.label || labels[item.name] || item.name) + " " + value + unit(item))
            }
        }
        return parts
    }
}
