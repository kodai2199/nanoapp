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
        const found = offers.filter(offer => !Messages.has(offer.problem)).length
        // being read is no fault, and no experiment yet
        const faulty = offers.filter(offer => Messages.has(offer.problem) && offer.problem.code !== "plugin-reading")
        const line = qsTr("%n experiment(s) found", "", found)
        // by cause: a duplicate or a manifest not synced is not an unreadable one
        const count = code => faulty.filter(offer => offer.problem.code === code).length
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

    // The empty state's second line: where experiments are put (no folder exists yet: said plainly).
    function emptyText(places) {
        if (places.length === 0)
            return qsTr("Experiments come in plugins, and no plugins folder exists yet.")
        return qsTr("Experiments come in plugins: put them in %1.").arg(list(places))
    }

    // What stands before the folder links under the cards.
    function lookedFor(list) {
        return list.length === 0 ? qsTr("No plugins folder exists yet") : qsTr("Plugins are looked for in")
    }

    // The run is over for the window (it ended or was stopped) but the core may still be finishing it.
    function finished(busy, outcome) {
        return !busy && outcome !== ""
    }

    // Why an experiment cannot start, one sentence: the bridge's problem `blocker` in the app's language.
    // `ended`: the run is over for the window (stopped, done) and the core still finishes it (safe,
    // exports): the problem then carries what it says of that in `ending`.
    function blocker(blocker, ended) {
        return Messages.said(ended && blocker.ending ? blocker.ending : blocker)
    }

    // The way out of a blocker: "instruments" (the Instruments section), "run" (the page of the run that goes),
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
        case "instruments-busy":
            return "instruments" // lint-ok: a code, not shown
        case "run-active":
            return ended ? "" : "run" // lint-ok: a code, not shown (a run that is over has nowhere to go to)
        case "preparing":
            return "prepare" // lint-ok: a code, not shown
        case "driver-replaced":  // not "instruments": the whole sentence stays under Start
            return "refresh" // lint-ok: a code, not shown
        case "form-outdated":
            return "open" // lint-ok: a code, not shown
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
        case "instruments":
        case "refresh":
            return qsTr("Go to the instruments")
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

    // What a build is doing, in a few words: `progress` is `prepareProgress` of a plugin (`step`, `name`,
    // `size`, `done`, `total`); "" when it says nothing yet.
    function prepareLine(progress) {
        if (progress === undefined)
            return ""
        switch (progress.step) {
        case "resolving":
            return qsTr("Resolving packages…")
        case "fetching":
            return qsTr("Fetching packages…")
        case "python":
            return progress.size !== "" ? qsTr("Downloading Python (%1)").arg(progress.size) : qsTr("Downloading Python…")
        case "downloading":
            if (progress.name === "")
                return qsTr("%1 of %2 downloaded").arg(progress.done).arg(progress.total)
            return progress.total > 1 ? qsTr("Downloading %1 (%2) · %3 of %4 done").arg(progress.name).arg(progress.size)
                .arg(progress.done).arg(progress.total) : qsTr("Downloading %1 (%2)").arg(progress.name).arg(progress.size)
        case "installing":
            return qsTr("Installing packages…")
        case "installed":
            return qsTr("Finishing…")
        default:
            return ""
        }
    }

    // A "preparing" word with what the build is doing, if it says, and `extra` after it (the time it took).
    function preparing(progress, word, extra) {
        return [word, prepareLine(progress), extra].filter(part => part !== "").join(" · ")
    }

    // The one line that says whether an experiment can start: {tone, text, action}. `tone` is an
    // AppStateDot status; `action` a way out (see `blockerAction`, or "cancel" while preparing). `now`
    // is the clock in seconds, as `offer.since` is. `progress` says how the build goes (`Experiments.prepareProgress`
    // of the offer's plugin), when it is known.
    function status(offer, now, ended, progress) {
        if (offer.problem?.code === "plugin-reading")
            return { tone: "busy", text: qsTr("Reading…"), action: "" }
        if (Messages.has(offer.problem))
            return { tone: "bad", text: qsTr("Not listed as an experiment"), action: "" }
        if (offer.preparing)
            return { tone: "busy", text: preparing(progress, qsTr("Preparing plugin (first time only)"), Format.elapsed(now - offer.since)), action: "cancel" } // lint-ok: cancel is a code, not shown
        const first = offer.blocker ?? {}
        if (first.code === undefined)
            return { tone: "ok", text: qsTr("Ready"), action: "" }
        return { tone: first.code === "not-safe" ? "bad" : "warn", text: blocker(first, ended), action: blockerAction(first, ended) }
    }

    // A refused action of the list, one sentence; `plugin` names the one whose build failed.
    function refusal(problem, plugin) {
        const said = Messages.said(problem)
        return plugin !== undefined ? qsTr("The plugin “%1” could not be prepared. %2").arg(plugin).arg(said) : said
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
    function channelText(channel, label) {
        const at = String(channel ?? "").indexOf(":")
        const plain = at < 0 ? String(channel ?? "") : qsTr("%1 · %2").arg(channel.slice(0, at)).arg(channel.slice(at + 1))
        return (label ?? "") !== "" ? qsTr("%1 — %2").arg(plain).arg(label) : plain
    }

    // What a channel is held to, read-only under its box: "Maximum voltage 25 V · Largest jump 1 V" (`{name: value}`).
    function limitsLine(limits) {
        const units = { max_voltage: "V", current_limit: "A", max_step: "V", step_delay: "s" } // lint-ok: limit names and units, not shown
        return Object.keys(limits ?? ({})).map(name => qsTr("%1 %2").arg(InstrumentsWords.limitLabel(name, "")).arg(name in units
            ? Format.quantity(limits[name], units[name]) : String(limits[name]))).join(" · ")
    }

    // The levels one role sets in order, as its path: the first, each turn and the last ("-20 → 20 → -20").
    function planPath(levels, unit) {
        const keep = []
        levels = levels ?? []
        for (let at = 0; at < levels.length; at++) {
            const before = at > 0 ? levels[at] - levels[at - 1] : 0
            const after = at < levels.length - 1 ? levels[at + 1] - levels[at] : 0
            if (at === 0 || at === levels.length - 1 || (before > 0) !== (after > 0) || (before === 0) !== (after === 0))
                keep.push(Number(Number(levels[at]).toPrecision(6)))
        }
        return foldRepeats(foldSteps(keep.filter((value, at) => at === 0 || value !== keep[at - 1]))).join(" → ") + ((unit ?? "") !== "" ? " " + unit : "")
    }

    // Five levels or more an equal step apart are said by their ends and the step: "−20 → 20 in steps of 1"; a
    // run that comes back by the same step goes on the same line ("−20 → 20 → −20 in steps of 1").
    function foldSteps(values) {
        const text = value => Format.minus(String(value))
        const said = []
        let chain = null
        let shared = false // values[at] was said as the end of the chain before
        const close = () => {
            if (chain)
                said.push(qsTr("%1 in steps of %2").arg(chain.ends.join(" → ")).arg(text(chain.step)))
            chain = null
        }
        let at = 0
        while (at < values.length) {
            let end = at
            const step = at + 1 < values.length ? values[at + 1] - values[at] : 0
            if (step !== 0) {
                end = at + 1
                while (end + 1 < values.length && Math.abs(values[end + 1] - values[end] - step) <= 1e-9 * Math.abs(step))
                    end++
            }
            if (end - at + 1 >= 5) {
                const size = Number(Math.abs(step).toPrecision(6))
                if (chain && shared && chain.step === size) {
                    chain.ends.push(text(values[end]))
                } else {
                    close()
                    chain = { step: size, ends: [text(values[at]), text(values[end])] }
                }
                at = end
                shared = true
                if (at === values.length - 1)
                    break
                continue
            }
            close()
            if (!shared)
                said.push(text(values[at]))
            shared = false
            at++
        }
        close()
        return said
    }

    // A pattern of levels said five times or more in a row is said once with its count: "0 → 1 → 0 (×5)". The
    // pattern's first level after its last repeat closes it, as a sweep back ends where it began.
    function foldRepeats(levels) {
        const said = []
        let at = 0
        while (at < levels.length) {
            let fold = null
            for (let size = 1; !fold && at + size * 5 <= levels.length; size++) {
                const same = from => levels.slice(from, from + size).every((text, index) => text === levels[at + index])
                let count = 1
                while (at + (count + 1) * size <= levels.length && same(at + count * size))
                    count++
                if (count >= 5)
                    fold = { size: size, count: count }
            }
            if (!fold) {
                said.push(levels[at++])
                continue
            }
            const pattern = levels.slice(at, at + fold.size)
            at += fold.size * fold.count
            if (levels[at] === pattern[0])
                pattern.push(levels[at++])
            said.push(qsTr("%1 (×%2)").arg(pattern.join(" → ")).arg(fold.count))
        }
        return said
    }

    // "162 points · about 1 min 10 s" (the time only when the plan says it).
    function planCount(plan) {
        const count = qsTr("%n point(s)", "", plan.points ?? 0)
        return plan.seconds === null || plan.seconds === undefined ? count : qsTr("%1 · about %2").arg(count).arg(Format.duration(plan.seconds))
    }

    // A pick whose channel the instruments no longer offers, under its row: the row knows it, the bridge does not.
    function notOnInstruments(channel) {
        return qsTr("%1 is not on the instruments").arg(channelText(channel))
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

    // Under "Add a DC source" while the instruments have no channel of the role left.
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

    // A channel a run left on, on the instruments: "kept on at 0.50 V".
    function keptAt(kept) {
        return (kept.unit ?? "") !== "" ? qsTr("kept on at %1 %2").arg(kept.value).arg(kept.unit) : qsTr("kept on at %1").arg(kept.value)
    }

    // The columns a run writes, under the form: "Writes: gate, X, Y".
    function writes(columns) {
        return qsTr("Writes: %1").arg(columns.map(item => item.label).join(", "))
    }

    // The label of parameter `name` among the declared `parameters`.
    function labelOf(parameters, name) {
        return (parameters ?? []).find(item => item.name === name)?.label ?? name
    }

    // The way out of the line under Start: as the list's, and "zero" for outputs that are not at zero.
    function startAction(blocker, ended) {
        return blocker.code === "output-not-zero" ? "zero" : blockerAction(blocker, ended) // lint-ok: a code, not shown
    }

    // The start refused, with its cause: what the red message says (and the line under Start, when it is the same).
    function couldNotStart(cause) {
        return qsTr("Could not start: %1").arg(cause)
    }

    // A refusal of the page, as one sentence; `action` is the slot refused, `problem` what the bridge said.
    function pageRefusal(action, problem) {
        // a Stop, Pause or Resume that finds the run over (it ended as the key was pressed): nothing to say
        if (["stop", "pause", "resume"].includes(action) && problem.code === "no-run") // lint-ok: codes, not shown
            return ""
        const said = Messages.said(problem)
        if (action === "start" || action === "confirmStart")
            return couldNotStart(said)
        if (["export", "showFolder", "copyDetails"].includes(action) && problem.code !== "locked") // lint-ok: actions, not shown
            return Messages.refusal(action, problem)
        return said
    }

    // "vds = 0.2 V" for each parameter that differs, one entry of the queue; "gate = None" for a role left empty.
    function differs(list) {
        const text = item => item.kind === "role" && item.text === "" ? noPick() : Format.quantity(item.text, item.unit)
        return list.map(item => qsTr("%1 = %2").arg(item.name).arg(text(item))).join(" · ")
    }

    // A detail from a signal as a JS array (a list from a signal is a list-like object, not always an array).
    function listOf(detail) {
        return Array.isArray(detail) ? detail
            : detail !== null && typeof detail === "object" && detail.length !== undefined ? Array.from(detail)
            : [String(detail ?? "")]
    }

    // The problems of a series (`Queue.seriesPreview().problem.code`, or a refusal of `addSeries`).
    readonly property var seriesCodes: [
        "series-empty", "series-not-a-number", "series-ambiguous", "bad-range", "step-zero", "step-away", "series-too-many", // lint-ok: codes, not shown
        "series-not-an-integer", "series-below-min", "series-above-max", "series-not-a-choice", "not-numeric", // lint-ok: codes, not shown
        "series-unknown-parameter", "series-invalid" // lint-ok: codes, not shown
    ]

    // The line under the values of the series dialog: the problem, or "That makes 5 runs: 0.1, 0.2, ...";
    // `preview` is what `Queue.seriesPreview` answered ({count, values, problem}).
    function seriesText(preview) {
        if (Messages.has(preview.problem))
            return Messages.said(preview.problem)
        const values = listOf(preview.values).join(", ")
        const more = preview.count > listOf(preview.values).length ? qsTr("%1, …").arg(values) : values
        if (preview.runs !== undefined && preview.runs !== preview.count)
            return qsTr("That makes %1 runs in %2 steps: %3").arg(preview.runs).arg(preview.count).arg(more)
        return preview.count === 1 ? qsTr("That makes one run: %1").arg(more) : qsTr("That makes %1 runs: %2").arg(preview.count).arg(more)
    }

    // The queue's own refusals: they stand alone, whatever was asked.
    readonly property var queueOwn: [
        "closed", "unknown-entry", "unknown-experiment", "entry-lost", "unavailable", "internal", "locked" // lint-ok: codes, not shown
    ]

    // The refusal of a queue action, one sentence; `problem` is what `Queue.refusedProblem` said.
    function queueRefusal(action, problem) {
        const said = Messages.said(problem)
        if ((action === "addSeries" || action === "repeatSeries") && seriesCodes.includes(problem.code))
            return qsTr("Could not add the series: %1").arg(said)
        if (action === "add" || action === "addSeries" || action === "repeatSeries")
            return qsTr("Could not add to the queue: %1").arg(said)
        if (problem.code === "leaving")
            return qsTr("%1: the queue cannot change").arg(said)
        if (queueOwn.includes(problem.code))
            return said
        if (action === "run")
            return qsTr("Could not run the queue: %1").arg(said)
        if (action === "proceed")
            return qsTr("Could not continue: %1").arg(said)
        return said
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
        return code === "held-not-safe" || code === "held-failed" ? "danger" : "warning" // lint-ok: name or a tone code, not shown
    }
    // "Continue" is the main button only where going on is the sure next step; elsewhere the core decides.
    function heldContinueVariant(code) {
        return code === "held-stopped" || code === "held-point" ? "accent" : "plain" // lint-ok: name or a variant code, not shown
    }

    // Why the queue waits for "Continue"; `held` is `Queue.held` (the hold said and, for a check at the
    // turn, its `blockers`, `problems` and `refusal`, each said).
    // `rich`: as rich text for the card (a label's subscript drawn, everything else escaped), else plain.
    function heldText(held, parameters, rich) {
        const say = text => rich === true ? Format.escaped(text) : text
        if (held.code !== "held-refused")
            return say(Messages.said(held))
        // a summary that changed is no failure to start: it stands as its own sentence
        if (held.refusal?.code === "confirm-changed" && (held.blockers ?? []).length === 0 && Object.keys(held.problems ?? {}).length === 0)
            return say(Messages.said(held.refusal))
        return qsTr("Cannot start: %1").arg(heldCause(held, parameters, rich === true))
    }

    // What stopped a queued run from starting: the blocker, else the first wrong field, else what
    // has no field (the summary, the runner's own refusal), else the hold's own words.
    function heldCause(held, parameters, rich) {
        const say = text => rich ? Format.escaped(text) : text
        const blockers = held.blockers ?? []
        if (blockers.length > 0)
            return say(Messages.said(blockers[0]))
        const names = Object.keys(held.problems ?? {})
        if (names.length > 0) {
            const label = labelOf(parameters, names[0])
            return qsTr("%1: %2").arg(rich ? Format.rich(label) : Format.plain(label)).arg(say(Messages.said(held.problems[names[0]])))
        }
        if (Messages.has(held.refusal))
            return say(Messages.said(held.refusal))
        return say(Messages.said(held))
    }

    // The lines a `confirm-changed` hold differs by, to tell it in full: the two summaries read place by place
    // (a line moved or said once more is a change), "Was: <line>" and "Now: <line>" where they differ. Lines that
    // read the same in this language all the same are listed as they are now. `held` is `Queue.held`;
    // nothing for any other hold.
    function changedLines(held) {
        const detail = held.changed ?? []
        if (detail.length < 2)
            return []
        const was = detail[0]
        const now = detail[1]
        const all = []
        for (let i = 0; i < Math.max(was.length, now.length); i++) {
            if (was[i] === now[i])
                continue
            if (i < was.length)
                all.push(qsTr("Was: %1").arg(was[i]))
            if (i < now.length)
                all.push(qsTr("Now: %1").arg(now[i]))
        }
        return all.length > 0 ? all : now.map(line => qsTr("Now: %1").arg(line))
    }

    // As many of them as a notification holds.
    function toldLines(held) {
        const all = changedLines(held)
        const told = all.slice(0, 6)
        if (all.length > told.length)
            told.push(qsTr("and %n more", "", all.length - told.length))
        return told
    }

    // Leaving the project while a run goes or entries wait (`Run.leaveFacts`, `Run.leaveReason`).
    function leaveRun(title) {
        return qsTr("A run is going: %1. Stop it and leave?").arg(title)
    }

    function leaveQueue(count) {
        return qsTr("%n run(s) are waiting in the queue and will be dropped.", "", count)
    }

    function leaveQueueOn() {
        return qsTr("The queue is on; leaving switches it off.")
    }

    // Channels a run left on (`Run.leaveFacts.kept`): leaving closes the instruments, which brings every output to zero.
    // `refresh`: the instruments are asked to open again, the project stays (`Run.leaveFacts.refresh`).
    function leaveKept(count, refresh) {
        return refresh ? qsTr("%n channel(s) are kept on by a run. Refreshing brings them to zero.", "", count)
            : qsTr("%n channel(s) are kept on by a run. Leaving brings them to zero.", "", count)
    }

    // One of them, as the instruments words it: "gate kept on at 1.200 V" (`item` from `Instruments.kept`, its value already text).
    function leaveKeptRow(item) {
        const name = RunWords.keptName(item.role, item.instrument + ":" + item.channel)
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
    // Notes that could not be saved while the window is being closed (`Run.leaveFacts.notes`: the runs' folder names).
    function leaveNotes(runs) {
        return qsTr("These runs’ notes are not saved, and are lost if you quit: %1.").arg(runs.join(", "))
    }
    function leaveConfirm(running, changing, refresh) {
        if (refresh)  // never asked while a run goes
            return qsTr("Refresh")
        return running ? qsTr("Stop and leave") : changing ? qsTr("Quit anyway") : qsTr("Leave")
    }

    function leftWorkers(count) {
        return qsTr("%n program(s) of the run may still be alive.", "", count)
    }

    function leftInstruments(names) {
        return qsTr("Instruments lent to the run and not given back: %1.").arg(names.join(", "))
    }

    // What a channel's limits allow, one line, read-only beside its box: "25 V · 1 µA · steps of 1 V every 0.3 s".
    function limitsShort(limits) {
        const found = []
        const have = limits ?? ({})
        const wait = qsTr("%1 s").arg(String(Number(Number(have.step_delay).toPrecision(6))))
        if (have.max_voltage !== undefined)
            found.push(Format.quantity(have.max_voltage, "V")) // lint-ok: unit symbol V, same in every language
        if (have.current_limit !== undefined)
            found.push(Format.quantity(have.current_limit, "A")) // lint-ok: unit symbol A, same in every language
        if (have.max_step !== undefined && have.step_delay !== undefined)
            found.push(qsTr("steps of %1 every %2").arg(Format.quantity(have.max_step, "V")).arg(wait)) // lint-ok: unit symbol V, same in every language
        else if (have.max_step !== undefined)
            found.push(qsTr("steps of %1").arg(Format.quantity(have.max_step, "V"))) // lint-ok: unit symbol V, same in every language
        else if (have.step_delay !== undefined)
            found.push(qsTr("every %1").arg(wait))
        return found.join(" · ")
    }

    // The folded Connections row: "gate → smu1 a (back gate) · drain → smu1 b (drain)" (`parts`: `[{role, channels: [{channel, label}]}]`).
    function wiresSummary(parts) {
        return parts.map(part => {
            const text = part.channels.map(item => {
                const at = String(item.channel).indexOf(":")
                const plain = at < 0 ? String(item.channel) : qsTr("%1 %2").arg(item.channel.slice(0, at)).arg(item.channel.slice(at + 1))
                return (item.label ?? "") !== "" ? qsTr("%1 (%2)").arg(plain).arg(item.label) : plain
            }).join(", ")
            return qsTr("%1 → %2").arg(part.role).arg(text !== "" ? text : noPick())
        }).join(" · ")
    }

    function confirmFirst() {
        return qsTr("Confirm the connections first")
    }

    // The role a plan sweeps (the one with most different levels) first, then the others, each `{role, levels, swept}`.
    // a plan key is a pick ("sine", or "aux[1]": the role and its place in a list) or a parameter's name
    function planKey(key) {
        const found = /^(.+)\[(\d+)\]$/.exec(key)
        return { role: found ? found[1] : key, index: found ? Number(found[2]) : 0, listed: found !== null }
    }
    // what a plan key names: the pick's role (a list's picks counted from 1) or the parameter's label
    function planName(key, experiment) {
        const at = planKey(key)
        const role = (experiment?.roles ?? []).find(item => item.name === at.role)
        if (role !== undefined)
            return at.listed ? qsTr("%1 %2").arg(role.label).arg(at.index + 1) : role.label
        return (experiment?.parameters ?? []).find(item => item.name === key)?.label ?? key
    }
    function planPaths(plan) {
        const levels = plan?.levels ?? ({})
        const found = Object.keys(levels).map(role => ({ role: role, levels: levels[role], swept: false, distinct: new Set(levels[role]).size }))
        found.sort((a, b) => b.distinct - a.distinct)
        if (found.length > 0 && found[0].distinct > 1)
            found[0].swept = true
        return found
    }

    // The way `path` goes at point `here` inside [from, to]: 1 up, -1 down, 0 neither (the nearest step that moves, back first).
    function wayAt(path, here, from, to) {
        for (let at = Math.min(here, to); at > from; at--) {
            if (path[at] !== path[at - 1])
                return Math.sign(path[at] - path[at - 1])
        }
        for (let at = Math.max(here, from) + 1; at <= to; at++) {
            if (path[at] !== path[at - 1])
                return Math.sign(path[at] - path[at - 1])
        }
        return 0
    }

    // Under the plot while a run goes, read from the plan's paths and how many points came; "" without a plan.
    // One role varies ("gate going up · leg 1 of 2"): which way it goes and which leg of its path it is on.
    // Two vary, a map ("line 12 of 41 · drain going up"): the line the outer role is on and the way the inner one goes.
    // A plan with `rows` (the points of one repeat) says "repeat 2 of 3 · row 41 of 200" instead, or
    // only "row 41 of 200" with one repeat.
    // `experiment`: `Run.experiment`, to say a pick or a parameter by its label.
    function legText(plan, points, experiment) {
        if (plan?.rows > 0 && plan.points > 0) {
            const at = Math.min(points ?? 0, plan.points - 1)
            const repeats = Math.ceil(plan.points / plan.rows)
            const row = at % plan.rows + 1
            if (repeats === 1)
                return qsTr("row %1 of %2").arg(row).arg(plan.rows)
            return qsTr("repeat %1 of %2 · row %3 of %4").arg(Math.floor(at / plan.rows) + 1).arg(repeats).arg(row).arg(plan.rows)
        }
        const varying = planPaths(plan).filter(item => item.distinct > 1)
        if (varying.length === 0 || !(plan.points > 0))
            return ""
        const nameOf = key => planName(key, experiment)
        const length = varying[0].levels.length
        const here = Math.min(length - 1, Math.max(0, Math.round((points ?? 0) / plan.points * (length - 1))))
        if (varying.length > 1) {
            // the outer role changes least often along the path; a line is a stretch of it at one level
            const changes = item => item.levels.reduce((sum, level, at) => sum + (at > 0 && level !== item.levels[at - 1] ? 1 : 0), 0)
            const [outer, inner] = [...varying.slice(0, 2)].sort((a, b) => changes(a) - changes(b))
            let line = 1, lines = 1, from = 0, to = length - 1
            for (let at = 1; at < length; at++) {
                if (outer.levels[at] === outer.levels[at - 1])
                    continue
                lines++
                if (at <= here) {
                    line++
                    from = at
                } else if (to === length - 1) {
                    to = at - 1
                }
            }
            const sign = wayAt(inner.levels, here, from, to)
            const text = qsTr("line %1 of %2").arg(line).arg(lines)
            if (sign === 0)
                return text
            return qsTr("%1 · %2").arg(text).arg(sign > 0 ? qsTr("%1 going up").arg(nameOf(inner.role)) : qsTr("%1 going down").arg(nameOf(inner.role)))
        }
        const swept = varying[0]
        const path = swept.levels
        const legs = []
        for (let at = 1; at < path.length; at++) {
            const sign = Math.sign(path[at] - path[at - 1])
            if (sign === 0)
                continue
            if (legs.length === 0 || legs[legs.length - 1].sign !== sign)
                legs.push({ sign: sign, last: at })
            else
                legs[legs.length - 1].last = at
        }
        if (legs.length === 0)
            return ""
        let leg = legs.findIndex(item => here <= item.last)
        leg = leg < 0 ? legs.length - 1 : leg
        const label = nameOf(swept.role)
        const way = legs[leg].sign > 0 ? qsTr("%1 going up").arg(label) : qsTr("%1 going down").arg(label)
        return legs.length > 1 ? qsTr("%1 · leg %2 of %3").arg(way).arg(leg + 1).arg(legs.length) : way
    }
}
