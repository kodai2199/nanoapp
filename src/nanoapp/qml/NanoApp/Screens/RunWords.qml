pragma Singleton
import QtQuick
import NanoApp.Bridge

// The words of the runs: what the Runs bridge says in codes (an ending, a tag, a refusal), as the words people
// read. One word per state, wherever it is shown.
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
        if (queueOn)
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
            return qsTr("Running %1").arg(duration(elapsed))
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
    // as a tag of its own (its ending has no word yet).
    function tags(item) {
        const found = []
        for (const code of item.tags)
            found.push({ text: tag(code), tone: tagTone(code) })
        if (item.ending === "running")
            found.push({ text: ending("running"), tone: "accent" })  // lint-ok: a name or a tone code, not shown
        return found
    }

    // Seconds as "00:38" (minutes and seconds; "1:05:00" from an hour on).
    function duration(seconds) {
        const whole = Math.max(0, Math.floor(seconds))
        const two = value => (value < 10 ? "0" : "") + value
        return whole >= 3600 ? Math.floor(whole / 3600) + ":" + two(Math.floor(whole / 60) % 60) + ":" + two(whole % 60)
            : two(Math.floor(whole / 60)) + ":" + two(whole % 60)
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
        case "useValues":
            return qsTr("use the values of the run")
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
        case "nothing-shared":
            return qsTr("these runs have no plot in common")
        case "refused":
            return detail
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
        return code === "time" && !isNaN(new Date(value).getTime()) ? clock(value) : value
    }
    function fileName(path) {
        return path.split("/").pop().split("\\").pop()
    }

    // A reading as the bench writes it ("0.500 V", "48.3 nA"): volts fixed, three decimals; else three
    // significant digits with an SI prefix on the unit (a unit that has one already is not scaled).
    // A missing or not finite value is a dash.
    function reading(value, unit) {
        const end = unit !== "" ? " " + unit : ""
        if (value === null || value === undefined || typeof value !== "number" || !isFinite(value))
            return "–" + end
        if (unit === "V") {
            const text = value.toFixed(3)
            return (Number(text) === 0 ? "0.000" : text) + end
        }
        if (value === 0)
            return "0" + end
        const rounded = Number(value.toPrecision(3))
        const exponent = Math.floor(Math.log10(Math.abs(rounded)))
        const prefixed = /^[fpnµumkMG](V|A|Ohm|Ω|W|S|Hz|s|F|H|C|J)$/.test(unit)
        const step = prefixed || unit === "" ? 0 : Math.max(-15, Math.min(9, Math.floor(exponent / 3) * 3))
        const prefix = { "-15": "f", "-12": "p", "-9": "n", "-6": "µ", "-3": "m", "0": "", "3": "k", "6": "M", "9": "G" }[String(step)]  // lint-ok: SI prefixes, not words
        const text = (rounded / Math.pow(10, step)).toFixed(Math.max(0, 2 - (exponent - step)))
        return text + " " + prefix + unit
    }

    // What a kept channel is called: its role as the bench names it ("Gate", "Sources 1"), never the binding name.
    function keptName(role) {
        return BenchWords.roleNameOf(Bench.roles, String(role))
    }

    // "gate kept on at 1.200 V" (a value the instrument would not tell: "gate kept on").
    function keptText(role, value, unit) {
        const name = keptName(role)
        return typeof value === "number" && isFinite(value)
            ? qsTr("%1 kept on at %2").arg(name).arg(reading(value, unit ?? ""))
            : qsTr("%1 kept on").arg(name)
    }

    // The channels a run left on (`Run.result.kept`), for the result line.
    function keptList(kept) {
        return (kept ?? []).map(item => keptText(item.role, item.value, item.unit)).join(", ")
    }

    // What a finished action says (nothing for the ones that show themselves).
    function done(action, detail) {
        return action === "export" || action === "exportList" || action === "exportPng" || action === "exportCsv"
            ? qsTr("Exported: %1").arg(fileName(detail)) : ""
    }

    // "2026-11-29 14:02": a stamp as the lists show it, in local time.
    function when(stamp) {
        return new Date(stamp).toLocaleString(Qt.locale(Language.language), "yyyy-MM-dd HH:mm")
    }

    // "21 May" or, with the year, "21 May 2026": the day a stamp falls on, in local time.
    function day(stamp, withYear) {
        return new Date(stamp).toLocaleDateString(Qt.locale(Language.language), withYear ? "d MMM yyyy" : "d MMM")
    }

    function longWhen(stamp) {
        return new Date(stamp).toLocaleString(Qt.locale(Language.language), "d MMM yyyy HH:mm")
    }

    // "14:03:17": a log line's time, in local time.
    function clock(stamp) {
        return new Date(stamp).toLocaleTimeString(Qt.locale(Language.language), "HH:mm:ss")
    }

    // A number as it reads: a true minus sign.
    function number(text) {
        return text.startsWith("-") ? "−" + text.slice(1) : text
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
                parts.push(qsTr("%1 %2…%3%4, step %5").arg(stem).arg(number(item.value)).arg(number(sweep.stop.value))
                    .arg(unit(item)).arg(number(sweep.step.value)))
            } else {
                parts.push((item.label || labels[item.name] || item.name) + " " + number(item.value) + unit(item))
            }
        }
        return parts
    }
}
