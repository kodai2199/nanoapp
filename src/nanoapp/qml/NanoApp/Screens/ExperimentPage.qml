pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Layouts
import QtQml
import NanoApp.Theme
import NanoApp.Controls
import NanoApp.Bridge

// An experiment's page, before a run: the form (one field per declared parameter, then Name, Sample and Notes),
// the plot's place, the instruments the experiment needs and Start with the one line that says why it is off.
// Reads `Run` (the form, what is wrong, why it cannot start) and `Bench` (the roles); typing goes to
// `Run.setValue` at once and fields never take their text from the list of declared parameters, so the caret
// stays where it is when `values` and `problems` come back. Esc (the frame) goes back to the list. Part C of
// step 9 drives the same page during and after a run.
FocusScope {
    id: root
    objectName: "experimentPage"

    readonly property var experiment: Run.experiment
    readonly property var parameters: root.experiment.parameters ?? []
    readonly property var blocker: Run.blocker
    // The run is one, whatever experiment is shown: this page shows it only when it is this
    // experiment's (`Run.runShown`); another one shows its own form (the run bar tells the run).
    readonly property bool mine: Run.runShown
    readonly property bool elsewhere: Run.busy && !root.mine
    readonly property string runState: root.mine ? Run.state : "idle" // lint-ok: the bridge's state name, not shown
    readonly property var result: root.mine ? Run.result : ({})
    readonly property var runPlots: root.mine ? Run.plots : []
    readonly property bool going: Run.busy && root.mine
    // The form is the running one's: locked. Another experiment's form stays free, to set up the next measurement.
    readonly property bool formLocked: Run.locked && root.mine
    // A run has ended (`Run.result` is {} until then) and nothing goes now: the result line, its actions.
    readonly property bool ended: root.result.state !== undefined
    readonly property bool afterRun: root.ended && !root.going
    readonly property string outcome: root.ended ? RunWords.outcome(root.result.state) : ""
    readonly property bool failed: root.outcome === "failed"
    readonly property bool notSafe: root.ended && (root.result.safe === false || (root.result.notSafe ?? []).length > 0)
    readonly property string resultText: root.failed ? qsTr("Stopped by an error") : RunWords.ending(root.outcome)
    // points, time (a finished run only), safe or not, then what was exported (or why not)
    readonly property string resultDetail: {
        const result = root.result
        if (result.state === undefined)
            return ""
        const parts = []
        // a channel left on is not "at zero": the line says where it was left instead
        const outputs = result.safe === true && (result.kept ?? []).length > 0 ? RunWords.keptList(result.kept, !root.failed)
            : RunWords.outputsText(result.safe ?? null)
        // a channel meant to stay on that the ending zeroed: the line says so
        const zeroed = result.safe === true && (result.keptZeroed ?? []).length > 0 ? RunWords.keptZeroed(result.keptZeroed) : ""
        if (root.failed) {
            parts.push(outputs)
            if (zeroed !== "")
                parts.push(zeroed)
            parts.push(RunWords.pointsSaved(result.points ?? 0))
        } else {
            parts.push(RunWords.pointsText(result.points ?? 0))
            if (root.outcome === "done")
                parts.push(Format.duration(result.duration ?? 0))
            parts.push(outputs)
            if (zeroed !== "")
                parts.push(zeroed)
            const saved = RunWords.savedAs(result.exported ?? [])
            if (result.exporting === true)
                parts.push(qsTr("Exporting…"))
            else if (saved !== "")
                parts.push(saved)
        }
        for (const problem of result.exportProblems ?? [])
            parts.push(problem)
        return parts.join(" · ")
    }
    // Pause holds a run at its next checkpoint: only one that runs, or one that is held (Resume).
    readonly property bool canPause: root.runState === "running" || root.runState === "paused"
    // What is wrong with this form itself (a run going elsewhere passes): it cannot be queued either.
    readonly property bool queueable: Run.ownBlocker.code === undefined
    // The reason the line gives: while another experiment runs, the form's own one before "a run is going".
    readonly property var lineBlocker: root.elsewhere && !root.queueable ? Run.ownBlocker : root.blocker
    readonly property bool blocked: root.lineBlocker.code !== undefined
    readonly property var line: root.blocked ? ({ text: ExperimentWords.startLine(root.lineBlocker, root.parameters, ExperimentWords.finished(Run.busy, Run.state)),
        action: ExperimentWords.startAction(root.lineBlocker, ExperimentWords.finished(Run.busy, Run.state)) }) : ({ text: "", action: "" })
    // This form already waits in the queue (just added, or an earlier one with the same parameters),
    // ... and as it stands now: an edit after it was added is another run, not yet in the queue.
    readonly property bool queuedHere: Queue.entries.some(entry => entry.kind === "run" && entry.experiment === root.ref
        && Object.keys(entry.values).every(name => Run.values[name] === undefined || String(Run.values[name]) === String(entry.values[name])))
    readonly property var problemTexts: {
        const found = {}
        for (const name of Object.keys(Run.problems))
            found[name] = ExperimentWords.problem(Run.problems[name])
        return found
    }
    // The roles the experiment needs, as the instruments card shows them (kept while equal: a reading that
    // did not change never rebuilds the card, so a focused "Go to the bench" stays).
    property var roleRows: []
    property string message
    // What the last export wrote, said quietly under the result line until a run begins.
    property string exportNote
    // What the run's buttons show: set once, in `onGoingChanged`, after the focus is read there.
    property bool showGoing: false
    // The run ended with the focus on Pause or Stop and Start has not taken it yet.
    property bool focusPending: false
    // The experiment whose page is wanted with Start in focus (the Overview's "Use these parameters"): `focusPending` once it is open.
    property string startFor: ""
    // Where the focus waits meanwhile: Start takes it from there, and only from there.
    property Item parkedOn: null
    readonly property string ref: root.experiment.ref ?? ""
    property Item prevItem
    property Item nextItem
    // The crumb "Experiments": the way back, first in the Tab order.
    readonly property Item backButton: header.linkItem
    readonly property Item firstItem: backButton
    readonly property Item lastItem: plotCard.plotItem
    readonly property string projectName: Shell.project.split("/").join(" / ")
    readonly property bool queueHeld: Queue.held.code !== undefined
    // Hold after this run: offered while the queue goes, a run goes and a run waits; once asked, the line and Undo.
    readonly property bool holdAfterShown: Queue.on && root.going && Queue.waiting > 0 && !Queue.holdAfter
    readonly property bool holdsAfterShown: Queue.on && root.going && Queue.holdAfter
    // One tag: the state of the run, and which run of the queue it is while the queue goes.
    readonly property string stateText: {
        const state = root.going ? RunWords.going(Run.state) : root.ended ? (root.notSafe ? RunWords.endingNotSafe(root.outcome) : RunWords.ending(root.outcome)) : qsTr("Ready to configure")
        return root.mine && (Queue.on || Queue.held.code === "point") && Queue.position > 0 ? qsTr("%1 · %2").arg(state).arg(ExperimentWords.queuePosition(Queue.position, Queue.total)) : state
    }
    readonly property bool overlayOpen: exportMenu.opened || seriesDialog.opened || beforeRunDialog.opened
    readonly property alias body: body
    readonly property alias details: detailsCard
    readonly property alias plotCard: plotCard
    readonly property Item focused: Window.window ? Window.window.activeFocusItem : null
    readonly property bool inField: root.focused !== null && root.focused.cursorPosition !== undefined
    readonly property int pad: Theme.space2
    readonly property real leftWidth: Math.max(Theme.cardMinWidth, Math.round((column.width - Theme.gridGap) / 3))
    // What the status line says: Esc and the sections are the window's keys, the others this page's.
    readonly property var hints: keys.hints
    // The window's keys, to name them in `keys`.
    property var windowActions

    signal back
    signal goTo(string section)
    signal enterSidebar

    function holds(ancestor, item) {
        for (let found = item; found; found = found.parent) {
            if (found === ancestor)
                return true
        }
        return false
    }

    function named(item, name) {
        if (item.objectName === name && item.visible)
            return item
        for (const child of item.children) {
            const found = root.named(child, name)
            if (found)
                return found
        }
        return null
    }

    // Open for a run again: the page of `ref` takes Start (not the first field) once it is up.
    function startOnOpen(ref) {
        if (root.ref === ref)
            root.focusPending = true
        else
            root.startFor = ref
    }

    // The first thing to type in; Start never takes the focus first (a held Enter must not start a run).
    function focusMain(reason) {
        if (root.focusPending && !root.going) {
            root.settleAfterRun()
            return true
        }
        const first = root.named(paramsCard, "parameterInput") // lint-ok: an item's name, not shown
            ?? root.named(detailsCard, "runNameInput") // lint-ok: an item's name, not shown
        const target = first ?? backButton
        target.forceActiveFocus(reason ?? Qt.TabFocusReason)
        return true
    }

    function pauseOrResume() {
        if (Run.state === "paused")
            Run.resume()
        else if (root.canPause)
            Run.pause()
    }

    // The first result action, else Back: where the focus waits for Start.
    function parkItem() {
        for (const item of [exportButton, showButton, openInRunsButton]) {
            if (item.visible && item.enabled)
                return item
        }
        return backButton
    }

    // The run ended with the focus on its buttons (gone now): it goes to Start, or waits
    // on a result action until Start can have it.
    function settleAfterRun() {
        if (!root.focusPending)
            return
        if (startButton.visible && startButton.enabled) {
            root.focusPending = false
            root.parkedOn = null
            startButton.forceActiveFocus(Qt.TabFocusReason)
            return
        }
        root.parkedOn = root.parkItem()
        root.parkedOn.forceActiveFocus(Qt.TabFocusReason)
    }

    // Start is there and can be pressed: it takes the focus if it waits, or if there is
    // none; a user who moved on keeps the place.
    function startReady() {
        if (!root.focusPending || !startButton.visible || !startButton.enabled)
            return
        const now = root.focused
        if (now === root.parkedOn || !now || now === root || !now.visible || !now.enabled)
            startButton.forceActiveFocus(Qt.TabFocusReason)
        root.focusPending = false
        root.parkedOn = null
    }

    // Start was pressed and went with the run, or the focus sat in the form that is locked now:
    // it is on the page itself or on something dead (where Tab does not move), so it goes to Stop, the
    // button a run always has.
    function keepFocusInRun() {
        if (root.going && root.activeFocus && (root.focused === root || (root.focused && (!root.focused.visible || !root.focused.enabled || root.holds(paramsCard, root.focused) || root.holds(rolesCard, root.focused)))))
            stopButton.forceActiveFocus(Qt.TabFocusReason)
    }

    // this run's page in Runs: the record is read there
    function openInRuns() {
        Runs.open(Run.folder)
        root.goTo("runs") // lint-ok: code, not shown
    }

    function copyText(text) {
        clipboard.text = text
        clipboard.selectAll()
        clipboard.copy()
    }

    // The notes are kept first, then the run starts (a refusal comes back through `Run.refused`).
    function start() {
        root.message = ""
        detailsCard.commit()
        // one bench: while another experiment runs, Start waits and the form goes to the queue
        if (root.elsewhere)
            Queue.add()
        else if (!root.going)
            Run.start()
    }

    // The form as it stands (notes kept first) goes to the end of the queue; a refusal comes
    // back through `Queue.refused`.
    // One entry for each value of one parameter; the notes first, as for one entry.
    function addSeries(parameter, text, waitBetween) {
        root.message = ""
        detailsCard.commit()
        Queue.addSeries(parameter, text, waitBetween)
    }

    function addToQueue() {
        root.message = ""
        detailsCard.commit()
        Queue.add()
    }

    // The line's way out.
    function act(action) {
        if (action === "bench") {
            root.goTo("bench") // lint-ok: code, not shown
        } else if (action === "zero") {
            Bench.zero()
        } else if (action === "prepare") {
            Experiments.prepare(root.experiment.ref)
        } else if (action === "run") {
            const name = root.blocker.detail[0]
            Experiments.open(Experiments.offers.find(item => item.name === name)?.ref ?? (Run.runRef !== "" ? Run.runRef : root.experiment.ref))
        }
    }

    // The bench's entries of a role: the role itself, or `sources[0]`, `sources[1]` for a list (none yet: the role).
    // A list or optional role the form holds picks of: only the entries of the channels it picks (none: none).
    function entriesOf(name) {
        const found = Bench.roles.filter(item => item.role === name)
        const picks = Run.picks[name]
        const shape = (root.experiment.roles ?? []).find(item => item.name === name)?.shape
        if (picks !== undefined && (shape === "list" || shape === "optional"))
            return found.filter(item => picks.some(pick => pick.channel === item.channel)).map(item => item.name)
        return found.length > 0 ? found.map(item => item.name) : [name]
    }

    // The bench entries of every role the experiment uses, in order.
    function usedEntries() {
        // another experiment's page shows its own roles, not the run's
        const names = root.mine ? Run.usedRoles : (root.experiment.roles ?? []).map(item => item.name)
        return names.map(name => root.entriesOf(name)).reduce((all, entries) => all.concat(entries), [])
    }

    // A role's readings on one line: a channel that only reads, and whose kind names its readings,
    // says "X 1.20 mV · Phase 14.0 deg"; the others say "set ... · measured ...".
    function readingsOf(entry) {
        const named = (entry.readingsSi ?? []).some(item => item.label !== "")
        const sets = entry.readings.some(item => item.set)
        return named && !sets ? BenchWords.readingsRow(entry.readingsSi) : BenchWords.readingsLine(entry.readings)
    }
    // One role of the bench, as a row of the instruments card.
    function roleRow(name) {
        const entry = Bench.roles.find(item => item.name === name)
        if (!entry || entry.channel === "")
            return { role: BenchWords.roleNameOf(Bench.roles, name), instrument: "", channel: "", limits: "", simulated: false, noLimits: false,
                readings: "", problem: entry && entry.missingCode !== "" ? BenchWords.missingText(entry) : qsTr("no channel chosen") }
        const choice = entry.choices.find(item => item.value === entry.channel)
        const limits = entry.limitsState === "set" ? BenchWords.limitsLine(entry.limits) : ""
        return { role: BenchWords.roleNameOf(Bench.roles, name), instrument: choice ? choice.instrument : entry.channel.split(":")[0],
            channel: choice ? choice.channel : "", limits: limits, simulated: choice ? choice.simulated : false,
            noLimits: entry.accepted, problem: "",
            readings: root.readingsOf(entry) }
    }

    // Where the outputs of a held run stay: each role it uses, with its first reading that has a number.
    readonly property var heldRoles: root.usedEntries().map(name => {
        const entry = Bench.roles.find(item => item.name === name)
        const reading = entry ? entry.readings.find(item => !isNaN(parseFloat(item.value))) : undefined
        return reading ? { role: BenchWords.roleNameOf(Bench.roles, name), value: reading.value, unit: reading.unit } : null
    }).filter(item => item !== null)

    function syncRoles() {
        const next = root.usedEntries().map(name => root.roleRow(name))
        if (JSON.stringify(next) !== JSON.stringify(root.roleRows))
            root.roleRows = next
    }

    // body shows the focused control: the page scrolls to it.
    function reveal(item) {
        if (!item || !root.holds(column, item))
            return
        const top = item.mapToItem(column, 0, 0).y + column.y
        const bottom = top + item.height
        if (top - Theme.space3 < body.contentY)
            body.contentY = Math.max(0, top - Theme.space3)
        else if (bottom + Theme.space3 > body.contentY + body.height)
            body.contentY = Math.min(Math.max(0, body.contentHeight - body.height), bottom + Theme.space3 - body.height)
    }

    onFocusedChanged: root.reveal(root.focused)
    onRefChanged: {
        root.syncRoles()
        root.focusPending = root.startFor !== "" && root.startFor === root.ref
        root.startFor = ""
        root.parkedOn = null
    }
    onGoingChanged: {
        if (root.going) {
            root.exportNote = ""
            root.showGoing = true
            // the gap between two runs of the queue: the focus waited, Stop is back
            if (root.focusPending && root.parkedOn && root.focused === root.parkedOn)
                stopButton.forceActiveFocus(Qt.TabFocusReason)
            root.focusPending = false
            root.parkedOn = null
            Qt.callLater(root.keepFocusInRun)
        } else {
            // decided once, while Pause and Stop are still shown
            const had = root.holds(goingRow, root.focused)
            root.showGoing = false
            if (had) {
                root.focusPending = true
                root.settleAfterRun()
            }
        }
    }
    onVisibleChanged: if (visible) root.message = ""
    Component.onCompleted: {
        root.showGoing = root.going
        root.syncRoles()
    }

    Connections {
        target: Run
        function onRefused(action, code, detail) {
            const text = ExperimentWords.pageRefusal(action, code, detail, root.parameters)
            if (text !== "")
                root.message = text
        }
        function onUsedRolesChanged() { root.syncRoles() }
        // a refusal is about the form it was said of: an edit takes it back
        function onValuesChanged() { root.message = "" }
        function onRunShownChanged() { root.syncRoles() }
        function onPicksChanged() { root.syncRoles() }
        function onDone(action, detail) {
            if (action === "export")
                root.exportNote = RunWords.done(action, detail)
        }
        function onPlotChanged() { if (root.mine) plotCard.choose(Run.plot) }
    }
    Connections {
        target: Queue
        // the hold after this run asked or undone: its button is gone, the focus goes on to Stop
        function onHoldAfterChanged() { Qt.callLater(root.keepFocusInRun) }
        // An entry taken into the form: the first field is next to type in.
        function onDone(action) {
            if (action === "edit")
                Qt.callLater(root.focusMain)
        }
        function onRefused(action, code, detail) {
            // the detail is JSON text, but under `internal`, where it is the sentence
            root.message = ExperimentWords.queueRefusal(action, code, code === "internal" ? detail : JSON.parse(detail), root.parameters)
        }
    }
    Connections {
        target: Bench
        function onRolesChanged() { root.syncRoles() }
    }
    Connections {
        target: Language
        function onLanguageChanged() { root.syncRoles() }
    }

    // The keys of the page (the footer tells them). A key a text field uses never gets here (the field
    // takes it): Space pauses only off a field, the test for it the focused item's own, so a space typed
    // in the Notes is text. A key held down repeats: its repeats are taken and do nothing (a held
    // Ctrl+Enter must not start runs). Ctrl+H and Alt+1 .. Alt+9 (a plot) work also in a text field (Notes,
    // which would type the digit): shortcuts, not keys.
    AppActions {
        id: keys
        objectName: "experimentPageActions"
        inherit: root.windowActions
        actions: [
            { id: "queue", key: "Ctrl+Shift+Return", label: qsTr("add to queue"), run: () => root.addToQueue() }, // lint-ok: keys and ids, not shown: Ctrl+Shift+Return, queue
            { id: "start", key: "Ctrl+Return", label: qsTr("start"), run: () => root.start() }, // lint-ok: keys and ids, not shown: Ctrl+Return, start
            { id: "export", key: "Ctrl+E", label: qsTr("export"), enabled: root.afterRun, run: () => exportMenu.openAt(exportButton, Qt.point(0, exportButton.height)) }, // lint-ok: keys and ids, not shown: Ctrl+E, export
            { id: "stop", key: "Ctrl+.", label: qsTr("stop"), enabled: root.going, run: () => Run.stop() }, // lint-ok: keys and ids, not shown: Ctrl+., stop
            { id: "pause", key: "Space", label: Run.state === "paused" ? qsTr("resume") : qsTr("pause"), enabled: root.going && !root.inField, shown: root.going, run: () => root.pauseOrResume() }, // lint-ok: keys and ids, not shown: Space, pause
            { id: "hold", key: "Ctrl+H", label: root.holdAfterShown ? qsTr("hold after") : qsTr("undo hold"), global: true, enabled: root.visible && (root.holdAfterShown || root.holdsAfterShown), run: () => Queue.setHoldAfter(root.holdAfterShown) } // lint-ok: keys and ids, not shown: Ctrl+H, hold
        ].concat(Array.from({ length: 9 }, (_, index) => ({
            id: "plot-" + (index + 1), key: "Alt+" + (index + 1), silent: true, global: true, // lint-ok: an action id and a key, not shown
            enabled: root.visible && root.runPlots.length > 1, run: () => plotCard.choose(index)
        })))
        set: root.going ? "going" : root.elsewhere ? "elsewhere" : root.afterRun ? "afterRun" : "ready" // lint-ok: names, not shown
        sets: ({
            "going": ["pause", "stop", "hold", { ids: ["section-1", "section-2", "section-3"], label: qsTr("sections") }], // lint-ok: keys and ids, not shown: going, hold, pause, section-1, section-2, section-3, stop
            "elsewhere": [...(root.queueable ? [{ ids: ["start"], label: qsTr("add to queue") }] : []), { ids: ["back"], label: qsTr("all experiments") }, // lint-ok: keys and ids, not shown: elsewhere
                          { ids: ["section-1", "section-2", "section-3"], label: qsTr("sections") }], // lint-ok: keys and ids, not shown: section-1, section-2, section-3
            "afterRun": ["start", "export", { ids: ["back"], label: qsTr("all experiments") }, // lint-ok: keys and ids, not shown: afterRun, export, start
                         { ids: ["section-1", "section-2", "section-3"], label: qsTr("sections") }], // lint-ok: keys and ids, not shown: section-1, section-2, section-3
            "ready": ["start", "queue", { ids: ["back"], label: qsTr("all experiments") }, // lint-ok: keys and ids, not shown: queue, ready, start
                      { ids: ["section-1", "section-2", "section-3"], label: qsTr("sections") }] // lint-ok: keys and ids, not shown: section-1, section-2, section-3
        })
    }
    Keys.onPressed: event => { event.accepted = keys.handle(event) }

    Keys.onTabPressed: event => {
        const next = root.focused ? root.focused.nextItemInFocusChain(true) : null
        if (root.nextItem && next && !root.holds(root, next)) {
            root.nextItem.forceActiveFocus(Qt.TabFocusReason)
            event.accepted = true
        }
    }
    Keys.onBacktabPressed: event => {
        const before = root.focused ? root.focused.nextItemInFocusChain(false) : null
        if (root.prevItem && before && !root.holds(root, before)) {
            root.prevItem.forceActiveFocus(Qt.TabFocusReason)
            event.accepted = true
        }
    }

    // Where the other screens put theirs: the column is at most `contentMaxWidth` wide, centred in the area
    // right of the side bar, and starts `contentPadding` under its top.
    ColumnLayout {
        id: frame
        spacing: 0
        x: Math.max(Theme.space6, (root.width - width) / 2)
        y: Theme.contentPadding
        width: Math.min(root.width - Theme.space6 * 2, Theme.contentMaxWidth)
        height: root.height - Theme.contentPadding

        AppContentHeader {
            id: header
            objectName: "experimentHeader"
            crumbs: [qsTr("Experiments"), root.experiment.name ?? ""]
            linkedCrumb: 0
            linkName: "backButton" // lint-ok: an item's name, not shown
            onCrumbClicked: root.back()
            title: root.experiment.name ?? ""
            subtitle: root.mine && Run.runName !== "" ? qsTr("Run %1 · %2 · %3").arg(Run.runName).arg(Shell.userName).arg(root.projectName)
                : qsTr("%1 · %2").arg(Shell.userName).arg(root.projectName)
            Layout.fillWidth: true
            Layout.bottomMargin: Theme.space5
            beside: AppTag {
                objectName: "stateTag"
                text: root.stateText
                tone: root.going ? RunWords.goingTone(Run.state) : root.ended ? (root.notSafe ? "danger" : RunWords.endingTone(root.outcome)) : "accent"
            }

            ColumnLayout {
                spacing: Theme.space2
                Layout.alignment: Qt.AlignTop
                Layout.maximumWidth: Math.round(root.width / 2)

                AppButton {
                    id: startButton
                    objectName: "startButton"
                    visible: !root.going && !root.showGoing && (!Queue.on || root.elsewhere)
                    text: qsTr("Start")
                    variant: root.elsewhere ? "plain" : "accent"
                    large: true
                    enabled: Run.canStart
                    keys: root.elsewhere ? [] : [KeyLabels.ctrlEnter]
                    Layout.alignment: Qt.AlignRight
                    Layout.minimumWidth: implicitWidth
                    onEnabledChanged: root.startReady()
                    onVisibleChanged: root.startReady()
                    onClicked: root.start()
                }
                // Another experiment runs: Start waits for its end, and this is the way on.
                AppLabel {
                    objectName: "startWaitLine"
                    visible: root.elsewhere && root.queueable
                    text: root.queuedHere ? qsTr("Queued: starts when %1 ends").arg(Run.runExperiment)
                        : qsTr("Starts when %1 ends: add it to the queue").arg(Run.runExperiment)
                    role: "detail"
                    color: Theme.textSecondary
                    horizontalAlignment: Text.AlignRight
                    wrap: true
                    Layout.alignment: Qt.AlignRight
                    Layout.maximumWidth: Theme.cardMinWidth
                    Layout.minimumWidth: 0
                }
                AppButton {
                    id: queueNextButton
                    objectName: "queueNextButton"
                    visible: root.elsewhere
                    enabled: root.queueable
                    text: qsTr("Add to queue")
                    variant: "accent"
                    large: true
                    keys: [KeyLabels.ctrlEnter]
                    Layout.alignment: Qt.AlignRight
                    Layout.minimumWidth: implicitWidth
                    onClicked: root.start()
                }
                ColumnLayout {
                    spacing: Theme.space2
                    id: goingRow
                    visible: root.showGoing
                    Layout.alignment: Qt.AlignRight
                    Layout.minimumWidth: implicitWidth // the buttons stay whole

                    RowLayout {
                        objectName: "holdRow"
                        visible: root.holdAfterShown || root.holdsAfterShown
                        spacing: Theme.space2
                        Layout.alignment: Qt.AlignRight
                        Layout.minimumWidth: implicitWidth
                
                        AppLabel {
                            objectName: "holdsAfterLine"
                            visible: root.holdsAfterShown
                            text: Queue.position > 0 ? qsTr("Holds after run %1 of %2").arg(Queue.position).arg(Queue.total) : qsTr("Holds after this run")
                            color: Theme.warning
                            font.features: Theme.tabularDigits
                            Layout.alignment: Qt.AlignVCenter
                        }
                        AppButton {
                            id: holdAfterButton
                            objectName: "holdAfterButton"
                            visible: root.holdAfterShown
                            text: qsTr("Hold after this run")
                            keys: [KeyLabels.ctrlH]
                            Layout.minimumWidth: implicitWidth
                            onClicked: Queue.setHoldAfter(true)
                        }
                        AppButton {
                            id: undoHoldButton
                            objectName: "undoHoldButton"
                            visible: root.holdsAfterShown
                            text: qsTr("Undo")
                            keys: [KeyLabels.ctrlH]
                            Layout.minimumWidth: implicitWidth
                            onClicked: Queue.setHoldAfter(false)
                        }
                    }
                    RowLayout {
                        spacing: Theme.space2
                        Layout.alignment: Qt.AlignRight
                        Layout.minimumWidth: implicitWidth // two buttons stay whole

                        AppButton {
                            id: pauseButton
                            objectName: "pauseButton"
                            text: Run.state === "paused" ? qsTr("Resume") : qsTr("Pause")
                            // stays on until Run says it is over (`going`), or the focus on it would fall
                            // before the page has read it
                            enabled: root.canPause || (root.showGoing && RunWords.outcome(Run.state) !== "")
                            keys: [KeyLabels.space]
                            Layout.minimumWidth: implicitWidth
                            onClicked: root.pauseOrResume()
                        }
                        AppButton {
                            id: stopButton
                            objectName: "stopButton"
                            text: qsTr("Stop")
                            variant: "danger"
                            large: true
                            keys: [KeyLabels.ctrlPeriod]
                            Layout.minimumWidth: implicitWidth
                            onClicked: Run.stop()
                        }
                    }
                }
                AppLabel {
                    objectName: "stopHint"
                    visible: root.showGoing
                    text: qsTr("Stop: outputs go to zero")
                    role: "detail"
                    horizontalAlignment: Text.AlignRight
                    wrap: true
                    Layout.alignment: Qt.AlignRight
                    Layout.maximumWidth: Theme.cardMinWidth
                    Layout.minimumWidth: 0
                }
                AppLabel {
                    objectName: "pausedLine"
                    visible: root.runState === "paused" && root.heldRoles.length > 0
                    text: RunWords.pausedText(root.heldRoles)
                    color: Theme.warning
                    font.features: Theme.tabularDigits
                    wrap: true
                    Layout.fillWidth: true
                    Layout.preferredWidth: 0 // wraps at the buttons' width, never widens the header
                    Layout.minimumWidth: 0
                }
                RowLayout {
                    objectName: "startLineRow"
                    visible: root.blocked && !root.going && !(root.elsewhere && root.lineBlocker.code === "run-active")
                    spacing: Theme.space2
                    Layout.alignment: Qt.AlignRight
                    Layout.maximumWidth: Theme.cardMinWidth

                    AppLabel {
                        objectName: "startLine"
                        text: root.line.text
                        color: Theme.danger
                        horizontalAlignment: Text.AlignRight
                        wrap: true
                        Layout.fillWidth: true
                        Layout.minimumWidth: 0
                    }
                    AppButton {
                        id: lineAction
                        objectName: "startAction"
                        visible: root.line.action !== ""
                        text: ExperimentWords.actionText(root.line.action)
                        variant: "quiet"
                        small: true
                        Layout.alignment: Qt.AlignTop
                        Layout.minimumWidth: implicitWidth
                        onClicked: root.act(root.line.action)
                    }
                }
            }
        }
        AppMessage {
            objectName: "experimentMessage"
            visible: root.message !== ""
            tone: "error"
            text: root.message
            closeLabel: qsTr("Close")
            onClosed: root.message = ""
            Layout.fillWidth: true
            Layout.bottomMargin: Theme.space3
        }
        AppLabel {
            objectName: "awakeLine"
            visible: root.mine && Run.awakeProblem !== ""
            text: Run.awakeProblem
            role: "detail"
            color: Theme.textSecondary
            wrap: true
            Layout.fillWidth: true
            Layout.minimumWidth: 0
            Layout.bottomMargin: Theme.space3
        }
        AppScroller {
            id: body
            objectName: "experimentBody"
            contentHeight: column.height + column.y * 2
            Layout.fillWidth: true
            Layout.fillHeight: true
            Layout.leftMargin: -root.pad
            Layout.rightMargin: -root.pad

            RowLayout {
                id: column
                x: root.pad
                y: root.pad
                width: body.width - root.pad * 2
                // at least as tall as the window shows, so the plot takes what the other cards leave
                height: Math.max(implicitHeight, body.height - root.pad * 2)
                spacing: Theme.gridGap

                ColumnLayout {
                    spacing: Theme.gridGap
                    Layout.fillWidth: true
                    Layout.preferredWidth: root.leftWidth
                    Layout.minimumWidth: 0
                    Layout.alignment: Qt.AlignTop

                    RunRolesCard {
                        id: rolesCard
                        roles: root.experiment.roles ?? []
                        picks: Run.picks
                        hidden: Run.hidden
                        problems: Run.problems
                        benchRoles: Bench.roles
                        locked: root.formLocked
                        onAddRequested: (role, channel) => Run.addPick(role, channel)
                        onRemoveRequested: (role, index) => Run.removePick(role, index)
                        onMoveRequested: (role, from, to) => Run.movePick(role, from, to)
                        onChannelChosen: (role, index, channel) => Run.setPickChannel(role, index, channel)
                        onSettingEdited: (role, index, name, value) => Run.setPickSetting(role, index, name, value)
                        onEndingChosen: (role, index, ending) => Run.setPickEnding(role, index, ending)
                    }
                    RunParametersCard {
                        id: paramsCard
                        editable: true
                        locked: root.formLocked
                        cornerText: qsTr("Locked while measuring")
                        parameters: root.parameters
                        values: Run.values
                        problems: root.problemTexts
                        groups: root.experiment.groups ?? []
                        hidden: Run.hidden
                        files: Run.files
                        ref: root.ref
                        onFileChosen: (name, url) => Run.chooseFile(name, url)
                        onFileAgain: name => Run.readFileAgain(name)
                        onValueEdited: (name, text) => Run.setValue(name, text)
                        onSwitchEdited: (name, on) => Run.setValue(name, on)
                        onDefaultsClicked: Run.defaults()
                    }
                    // What the run writes: the columns of its layout.
                    AppLabel {
                        objectName: "writesLine"
                        visible: Run.columns.length > 0
                        text: ExperimentWords.writes(Run.columns)
                        role: "detail"
                        wrap: true
                        Layout.fillWidth: true
                        Layout.preferredWidth: 0
                        Layout.minimumWidth: 0
                    }
                    // More than one run: queue the form as it is, or make one run for each value of a parameter.
                    ColumnLayout {
                        objectName: "queueActions"
                        spacing: Theme.space2
                        Layout.fillWidth: true
                        Layout.minimumWidth: 0

                        AppLabel {
                            objectName: "moreRunsTitle"
                            text: qsTr("More than one run?")
                            role: "muted"
                        }
                        // Side by side while both fit whole, one under the other when not.
                        Flow {
                            id: moreRuns
                            spacing: Theme.space3
                            Layout.fillWidth: true
                            Layout.preferredWidth: 0

                            // while another experiment runs, the one above is the way on: not two of them
                            ColumnLayout {
                                visible: !root.elsewhere
                                spacing: Theme.space1
                                width: Math.min(moreRuns.width, Math.max(addToQueueButton.implicitWidth, Math.floor((moreRuns.width - moreRuns.spacing) / 2)))

                                AppButton {
                                    id: addToQueueButton
                                    objectName: "addToQueueButton"
                                    text: qsTr("Add to queue")
                                    enabled: root.queueable
                                    keys: [KeyLabels.ctrlShiftEnter]
                                    onClicked: root.addToQueue()
                                }
                                AppLabel {
                                    objectName: "addToQueueNote"
                                    text: Queue.on ? qsTr("Adds to the running queue") : qsTr("Run several, one after the other")
                                    role: "detail"
                                    wrap: true
                                    Layout.fillWidth: true
                                }
                            }
                            ColumnLayout {
                                spacing: Theme.space1
                                width: Math.min(moreRuns.width, Math.max(addSeriesButton.implicitWidth, Math.floor((moreRuns.width - moreRuns.spacing) / 2)))

                                AppButton {
                                    id: addSeriesButton
                                    objectName: "addSeriesButton"
                                    text: qsTr("Add a series…")
                                    enabled: seriesDialog.numeric.length > 0
                                    onClicked: seriesDialog.open()
                                }
                                AppLabel {
                                    objectName: "addSeriesNote"
                                    text: qsTr("One run for each value of a parameter")
                                    role: "detail"
                                    wrap: true
                                    Layout.fillWidth: true
                                }
                            }
                        }
                    }
                    RunDetailsCard {
                        id: detailsCard
                        editable: true
                        title: qsTr("Details (optional)")
                        folderNote: qsTr("in this project, named with your parameters")
                        locked: root.formLocked
                        cornerText: root.formLocked ? qsTr("Notes stay editable") : ""
                        name: Run.name
                        sample: Run.sample
                        notes: Run.notes
                        folderName: Run.folderName
                        onNameEdited: text => Run.setName(text)
                        onSampleEdited: text => Run.setSample(text)
                        onNotesCommitted: text => Run.setNotes(text)
                        onStartRequested: root.start()
                        onAddRequested: root.addToQueue()
                    }
                    QueueCard {
                        id: queueCard
                        parameters: root.parameters
                        onEmptied: addToQueueButton.forceActiveFocus(Qt.TabFocusReason)
                    }
                }
                ColumnLayout {
                    spacing: Theme.gridGap
                    Layout.fillWidth: true
                    Layout.preferredWidth: column.width - Theme.gridGap - root.leftWidth
                    Layout.minimumWidth: 0
                    Layout.fillHeight: true

                    RunPlotCard {
                        id: plotCard
                        Layout.fillHeight: true
                        onCurrentPlotChanged: if (root.mine && Run.plot !== plotCard.currentPlot) Run.setPlot(plotCard.currentPlot)
                        idle: root.runPlots.length === 0 && !root.ended
                        going: root.showGoing
                        progressLeft: Run.progress >= 0 ? qsTr("%1 of %2 points").arg(Run.doneCount).arg(Run.total) : RunWords.pointsText(Run.points)
                        progressMiddle: qsTr("%1 elapsed").arg(Format.duration(Run.elapsed))
                        progressRight: Run.progress >= 0 && Run.remaining >= 0 && Run.state !== "stopping" && Run.state !== "making safe" ? qsTr("about %1 left").arg(Format.duration(Run.remaining)) : ""
                        progressValue: Run.progress
                        idleText: qsTr("Not started")
                        emptyText: root.ended ? qsTr("No points saved") : qsTr("The plot appears when the run starts")
                        resultTone: root.notSafe ? "notsafe" : RunWords.resultTone(root.outcome) // lint-ok: code, not shown
                        resultText: root.resultText
                        resultDetail: root.resultDetail
                        details: root.failed ? [root.result.error ?? "", root.result.errorDetail ?? ""].filter(part => part !== "").join("\n") : ""
                        detailFacts: root.failed ? (root.result.errorFacts ?? []) : []
                        noteText: root.exportNote
                        noteAction: qsTr("Show")
                        onNoteActivated: Run.showFolder()
                        onCopyDetails: Run.copyDetails()
                        plots: root.runPlots.length > 0 ? root.runPlots
                            : (root.experiment.plots ?? []).map(item => ({ title: item.kind === "map" ? RunWords.mapTitle(item.titleLabels?.ys[0] ?? item.z, item.titleLabels?.x ?? item.x, item.y) : RunWords.plotTitle(item.titleLabels?.ys ?? item.y, item.titleLabels?.x ?? item.x), feed: null, logY: false }))
                        AppButton {
                            id: exportButton
                            objectName: "exportButton"
                            text: qsTr("Export as…")
                            iconName: "external-link"
                            small: true
                            keys: [KeyLabels.ctrlE]
                            onClicked: exportMenu.openAt(exportButton, Qt.point(0, exportButton.height))
                        }
                        AppButton {
                            id: showButton
                            objectName: "showButton"
                            text: qsTr("Show in the file manager")
                            iconName: "folder"
                            small: true
                            onClicked: Run.showFolder()
                        }
                        AppButton {
                            id: openInRunsButton
                            objectName: "openInRunsButton"
                            text: qsTr("Open in Runs")
                            iconName: "list"
                            small: true
                            onClicked: root.openInRuns()
                        }
                    }
                    RunInstrumentsCard {
                        id: instrumentsCard
                        roles: root.roleRows
                        inRun: root.going || Bench.lent // a run has the bench: another page's channels are in it too
                        onGoToBench: root.goTo("bench") // lint-ok: code, not shown
                    }
                    RunLogCard {
                        id: logCard
                        source: Run.log
                        visible: root.runState !== "idle"
                        onCopied: text => root.copyText(text)
                    }
                }
            }
        }
    }

    TextEdit {
        id: clipboard
        visible: false
        font.family: Theme.fontFamily
    }
    AppMenu {
        id: exportMenu
        objectName: "pageExportMenu"
        items: [
            { id: "csv", text: qsTr("Export as CSV"), iconName: "external-link" },  // lint-ok: the id csv of a menu entry, not shown
            { id: "feather", text: qsTr("Export as Feather"), iconName: "external-link" },  // lint-ok: the id feather of a menu entry, not shown
            { id: "png", text: qsTr("Export as PNG"), iconName: "external-link" }  // lint-ok: the id png of a menu entry, not shown
        ]
        onTriggered: itemId => Run.export(itemId)
    }

    BeforeRunDialog {
        id: beforeRunDialog
    }

    SeriesDialog {
        id: seriesDialog
        parameters: root.parameters
        onAdded: (parameter, text, waitBetween) => root.addSeries(parameter, text, waitBetween)
    }
}
