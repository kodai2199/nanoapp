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
    readonly property bool going: Run.busy
    // A run has ended (`Run.result` is {} until then) and nothing goes now: the result line, its actions.
    readonly property bool ended: Run.result.state !== undefined
    readonly property bool afterRun: root.ended && !root.going
    readonly property string outcome: root.ended ? RunWords.outcome(Run.result.state) : ""
    readonly property bool failed: root.outcome === "failed"
    readonly property bool notSafe: root.ended && (Run.result.safe === false || (Run.result.notSafe ?? []).length > 0)
    readonly property string resultText: root.failed ? qsTr("Failed: %1").arg(Run.result.error ?? "") : RunWords.ending(root.outcome)
    // points, time (a finished run only), safe or not, then what was exported (or why not)
    readonly property string resultDetail: {
        const result = Run.result
        if (result.state === undefined)
            return ""
        const parts = [RunWords.pointsText(result.points ?? 0)]
        if (root.outcome === "done")
            parts.push(RunWords.duration(result.duration ?? 0))
        parts.push(RunWords.safeText(result.safe ?? null))
        const kinds = RunWords.exportedKinds(result.exported ?? [])
        if (result.exporting === true)
            parts.push(qsTr("Exporting…"))
        else if (kinds !== "")
            parts.push(qsTr("Exported: %1").arg(kinds))
        for (const problem of result.exportProblems ?? [])
            parts.push(problem)
        return parts.join(" · ")
    }
    // Pause holds a run at its next checkpoint: only one that runs, or one that is held (Resume).
    readonly property bool canPause: Run.state === "running" || Run.state === "paused"
    readonly property bool blocked: root.blocker.code !== undefined
    readonly property var line: root.blocked ? ({ text: ExperimentWords.startLine(root.blocker, root.parameters),
        action: ExperimentWords.startAction(root.blocker) }) : ({ text: "", action: "" })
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
    // The run ended with the focus on Pause or Stop and Run again has not taken it yet.
    property bool focusPending: false
    // Where the focus waits meanwhile: Run again takes it from there, and only from there.
    property Item parkedOn: null
    readonly property string ref: root.experiment.ref ?? ""
    property Item prevItem
    property Item nextItem
    // The crumb "Experiments": the way back, first in the Tab order.
    readonly property Item backButton: header.linkItem
    readonly property Item firstItem: backButton
    readonly property Item lastItem: plotCard.plotItem
    readonly property string groupName: Shell.group.split("/").join(" / ")
    readonly property bool queueHeld: Queue.held.code !== undefined
    // One tag: the state of the run, and which run of the queue it is while the queue goes.
    readonly property string stateText: {
        const state = root.going ? RunWords.going(Run.state) : root.ended ? RunWords.ending(root.outcome) : qsTr("Ready to configure")
        return Queue.on && Queue.total > 0 ? qsTr("%1 · %2").arg(state).arg(ExperimentWords.queuePosition(Queue.position, Queue.total)) : state
    }
    readonly property bool overlayOpen: exportMenu.opened || seriesDialog.opened
    readonly property alias body: body
    readonly property alias fields: fieldsCard
    readonly property alias plotCard: plotCard
    readonly property Item focused: Window.window ? Window.window.activeFocusItem : null
    readonly property bool inField: root.focused !== null && root.focused.cursorPosition !== undefined
    readonly property int pad: Theme.space2
    readonly property real leftWidth: Math.max(Theme.cardMinWidth, Math.round((column.width - Theme.gridGap) / 3))
    readonly property var hints: {
        if (root.going)
            return [{ keys: [KeyLabels.space], label: Run.state === "paused" ? qsTr("resume") : qsTr("pause") },
                    { keys: [KeyLabels.ctrlPeriod], label: qsTr("stop") },
                    { keys: ["1", "2", "3"], label: qsTr("sections") }]
        if (root.afterRun)
            return [{ keys: [KeyLabels.enter], label: qsTr("run again") },
                    { keys: [KeyLabels.ctrlE], label: qsTr("export") },
                    { keys: [KeyLabels.esc], label: qsTr("all experiments") },
                    { keys: ["1", "2", "3"], label: qsTr("sections") }]
        return [{ keys: [KeyLabels.ctrlEnter], label: qsTr("start") },
                { keys: [KeyLabels.ctrlShiftEnter], label: qsTr("add to queue") },
                { keys: [KeyLabels.esc], label: qsTr("all experiments") },
                { keys: ["1", "2", "3"], label: qsTr("sections") }]
    }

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

    // The first thing to type in; Start never takes the focus first (a held Enter must not start a run).
    function focusMain(reason) {
        if (root.focusPending && !root.going) {
            root.settleAfterRun()
            return true
        }
        const first = root.named(paramsCard, "parameterInput") // lint-ok: an item's name, not shown
            ?? root.named(fieldsCard, "runNameInput") // lint-ok: an item's name, not shown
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

    // The first result action, else Back: where the focus waits for Run again.
    function parkItem() {
        for (const item of [exportButton, showButton, openInRunsButton]) {
            if (item.visible && item.enabled)
                return item
        }
        return backButton
    }

    // The run ended with the focus on its buttons (gone now): it goes to Run again, or waits
    // on a result action until Run again can have it.
    function settleAfterRun() {
        if (!root.focusPending)
            return
        if (runAgainButton.visible && runAgainButton.enabled) {
            root.focusPending = false
            root.parkedOn = null
            runAgainButton.forceActiveFocus(Qt.TabFocusReason)
            return
        }
        root.parkedOn = root.parkItem()
        root.parkedOn.forceActiveFocus(Qt.TabFocusReason)
    }

    // Run again is there and can be pressed: it takes the focus if it waits, or if there is
    // none; a person who moved on keeps the place.
    function runAgainReady() {
        if (!root.focusPending || !runAgainButton.visible || !runAgainButton.enabled)
            return
        const now = root.focused
        if (now === root.parkedOn || !now || now === root || !now.visible || !now.enabled)
            runAgainButton.forceActiveFocus(Qt.TabFocusReason)
        root.focusPending = false
        root.parkedOn = null
    }

    // Start or Run again was pressed and went with the run, or the focus sat in the form that is locked now:
    // it is on the page itself or on something dead (where Tab does not move), so it goes to Stop, the
    // button a run always has.
    function keepFocusInRun() {
        if (root.going && root.activeFocus && (root.focused === root || (root.focused && (!root.focused.visible || !root.focused.enabled || root.holds(paramsCard, root.focused)))))
            stopButton.forceActiveFocus(Qt.TabFocusReason)
    }

    // this run's page in Runs: the record is read there
    function openInRuns() {
        Runs.open(Run.folder)
        root.goTo("runs") // lint-ok: code, not shown
    }

    function runAgain() {
        root.message = ""
        fieldsCard.commit()
        if (!root.going)
            Run.runAgain()
    }

    function copyText(text) {
        clipboard.text = text
        clipboard.selectAll()
        clipboard.copy()
    }

    // The notes are kept first, then the run starts (a refusal comes back through `Run.refused`).
    function start() {
        root.message = ""
        fieldsCard.commit()
        if (!root.going)
            Run.start()
    }

    // The form as it stands (notes kept first) goes to the end of the queue; a refusal comes
    // back through `Queue.refused`.
    // One entry for each value of one parameter; the notes first, as for one entry.
    function addSeries(parameter, text) {
        root.message = ""
        fieldsCard.commit()
        Queue.addSeries(parameter, text)
    }

    function addToQueue() {
        root.message = ""
        fieldsCard.commit()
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
            Experiments.open(Experiments.offers.find(item => item.name === name)?.ref ?? root.experiment.ref)
        }
    }

    // One role of the bench, as a row of the instruments card.
    function roleRow(name) {
        const entry = Bench.roles.find(item => item.name === name)
        if (!entry || entry.channel === "")
            return { role: name, instrument: "", channel: "", limits: "", simulated: false, noLimits: false,
                readings: "", problem: entry && entry.missingCode !== "" ? BenchWords.missingText(entry) : qsTr("no channel chosen") }
        const choice = entry.choices.find(item => item.value === entry.channel)
        const limits = entry.limitsState === "set"
            ? entry.limits.filter(item => item.text !== "").map(item => qsTr("%1 %2").arg(BenchWords.limitLabel(item.name))
                .arg(item.unit !== "" ? item.text + " " + item.unit : item.text)).join(" · ") : ""
        return { role: name, instrument: choice ? choice.instrument : entry.channel.split(":")[0],
            channel: choice ? choice.channel : "", limits: limits, simulated: choice ? choice.simulated : false,
            noLimits: entry.accepted, problem: "",
            readings: entry.readings.map(item => qsTr("%1 %2").arg(item.name).arg(item.unit !== "" ? item.value + " " + item.unit : item.value)).join(" · ") }
    }

    // Where the outputs of a held run stay: each role it uses, with its first reading that has a number.
    readonly property var heldRoles: Run.usedRoles.map(name => {
        const entry = Bench.roles.find(item => item.name === name)
        const reading = entry ? entry.readings.find(item => !isNaN(parseFloat(item.value))) : undefined
        return reading ? { role: name, value: reading.value, unit: reading.unit } : null
    }).filter(item => item !== null)

    function syncRoles() {
        const next = Run.usedRoles.map(name => root.roleRow(name))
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
        root.focusPending = false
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

    // Alt+1 .. Alt+9 choose a plot, also from a text field (which would type the digit): a shortcut, not a key.
    Instantiator {
        model: 9
        delegate: Shortcut {
            required property int index
            sequence: "Alt+" + (index + 1)
            enabled: root.visible && Run.plots.length > 1
            onActivated: plotCard.choose(index)
        }
    }
    Connections {
        target: Run
        function onRefused(action, code, detail) {
            root.message = ExperimentWords.pageRefusal(action, code, detail, root.parameters)
        }
        function onUsedRolesChanged() { root.syncRoles() }
        function onDone(action, detail) {
            if (action === "export")
                root.exportNote = RunWords.done(action, detail)
        }
        function onPlotChanged() { plotCard.choose(Run.plot) }
    }
    Connections {
        target: Queue
        // An entry taken into the form: the first field is next to type in.
        function onDone(action) {
            if (action === "edit")
                Qt.callLater(root.focusMain)
        }
        function onRefused(action, code, detail) {
            root.message = ExperimentWords.queueRefusal(action, code, detail, root.parameters)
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

    // A key a text field uses never gets here (the field takes it): Space pauses only off a field. The
    // test for the field is the focused item's own, so a space typed in the Notes is text.
    // A key held down repeats: its repeats are taken and do nothing (a held Ctrl+Enter must not start runs).
    Keys.onPressed: event => {
        if ((event.key === Qt.Key_Return || event.key === Qt.Key_Enter) && (event.modifiers & Qt.ControlModifier) && (event.modifiers & Qt.ShiftModifier)) {
            if (!event.isAutoRepeat)
                root.addToQueue()
            event.accepted = true
        } else if ((event.key === Qt.Key_Return || event.key === Qt.Key_Enter) && (event.modifiers & Qt.ControlModifier)) {
            if (!event.isAutoRepeat)
                root.start()
            event.accepted = true
        } else if (event.key === Qt.Key_E && (event.modifiers & Qt.ControlModifier) && root.afterRun) {
            if (!event.isAutoRepeat)
                exportMenu.openAt(exportButton, Qt.point(0, exportButton.height))
            event.accepted = true
        } else if (event.key === Qt.Key_Period && (event.modifiers & Qt.ControlModifier) && root.going) {
            if (!event.isAutoRepeat)
                Run.stop()
            event.accepted = true
        } else if (event.key === Qt.Key_Space && event.modifiers === Qt.NoModifier && root.going && !root.inField) {
            if (!event.isAutoRepeat)
                root.pauseOrResume()
            event.accepted = true
        }
    }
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
            subtitle: Run.runName !== "" ? qsTr("Run %1 · %2 · %3").arg(Run.runName).arg(Shell.userName).arg(root.groupName)
                : qsTr("%1 · %2").arg(Shell.userName).arg(root.groupName)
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
                    visible: !root.going && !root.afterRun && !Queue.on
                    text: qsTr("Start")
                    variant: "accent"
                    large: true
                    enabled: Run.canStart
                    keys: [KeyLabels.ctrlEnter]
                    Layout.alignment: Qt.AlignRight
                    Layout.minimumWidth: implicitWidth
                    onClicked: root.start()
                }
                AppButton {
                    id: runAgainButton
                    objectName: "runAgainButton"
                    visible: root.ended && !root.showGoing && !Queue.on
                    text: qsTr("Run again")
                    variant: "accent"
                    large: true
                    enabled: Run.canStart
                    keys: [KeyLabels.enter]
                    Layout.alignment: Qt.AlignRight
                    Layout.minimumWidth: implicitWidth
                    onEnabledChanged: root.runAgainReady()
                    onVisibleChanged: root.runAgainReady()
                    onClicked: root.runAgain()
                }
                AppLabel {
                    objectName: "queueRunningLine"
                    visible: Queue.on && !root.queueHeld
                    text: qsTr("The queue is running: add to it")
                    color: Theme.textSecondary
                    horizontalAlignment: Text.AlignRight
                    wrap: true
                    Layout.alignment: Qt.AlignRight
                    Layout.maximumWidth: Theme.cardMinWidth
                    Layout.minimumWidth: 0
                }
                RowLayout {
                    spacing: Theme.space2
                    id: goingRow
                    visible: root.showGoing
                    Layout.alignment: Qt.AlignRight
                    Layout.minimumWidth: implicitWidth // two buttons stay whole

                    AppButton {
                        id: pauseButton
                        objectName: "pauseButton"
                        text: Run.state === "paused" ? qsTr("Resume") : qsTr("Pause")
                        large: true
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
                AppLabel {
                    objectName: "pausedLine"
                    visible: Run.state === "paused" && root.heldRoles.length > 0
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
                    visible: root.blocked && !root.going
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
            visible: Run.awakeProblem !== ""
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

                    RunParametersCard {
                        id: paramsCard
                        editable: true
                        locked: Run.locked
                        cornerText: qsTr("Locked in a run")
                        parameters: root.parameters
                        values: Run.values
                        problems: root.problemTexts
                        onValueEdited: (name, text) => Run.setValue(name, text)
                        onSwitchEdited: (name, on) => Run.setValue(name, on)
                        onDefaultsClicked: Run.defaults()
                    }
                    RunFieldsCard {
                        id: fieldsCard
                        editable: true
                        locked: Run.locked
                        cornerText: Run.locked ? qsTr("Notes stay editable") : qsTr("all optional")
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
                    Flow {
                        objectName: "queueActions"
                        spacing: Theme.space2
                        Layout.fillWidth: true
                        Layout.minimumWidth: 0

                        AppButton {
                            id: addToQueueButton
                            objectName: "addToQueueButton"
                            text: qsTr("Add to queue")
                            keys: [KeyLabels.ctrlShiftEnter]
                            onClicked: root.addToQueue()
                        }
                        AppButton {
                            id: addSeriesButton
                            objectName: "addSeriesButton"
                            text: qsTr("Add a series…")
                            enabled: seriesDialog.numeric.length > 0
                            onClicked: seriesDialog.open()
                        }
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
                        onCurrentPlotChanged: if (Run.plot !== plotCard.currentPlot) Run.setPlot(plotCard.currentPlot)
                        idle: Run.plots.length === 0 && !root.ended
                        going: root.showGoing
                        progressLeft: Run.progress >= 0 ? qsTr("%1 of %2 points").arg(Run.doneCount).arg(Run.total) : RunWords.pointsText(Run.points)
                        progressMiddle: qsTr("%1 elapsed").arg(RunWords.duration(Run.elapsed))
                        progressRight: Run.progress >= 0 && Run.remaining >= 0 ? qsTr("about %1 left").arg(RunWords.duration(Run.remaining)) : ""
                        progressValue: Run.progress
                        idleText: qsTr("Not started")
                        emptyText: root.ended ? qsTr("No points saved") : qsTr("The plot appears when the run starts")
                        resultTone: root.notSafe ? "notsafe" : RunWords.resultTone(root.outcome) // lint-ok: code, not shown
                        resultText: root.resultText
                        resultDetail: root.resultDetail
                        details: root.failed ? (Run.result.errorDetail ?? "") : ""
                        detailFacts: root.failed ? (Run.result.errorFacts ?? []) : []
                        noteText: root.exportNote
                        noteAction: qsTr("Show")
                        onNoteActivated: Run.showFolder()
                        onCopyDetails: Run.copyDetails()
                        plots: Run.plots.length > 0 ? Run.plots
                            : (root.experiment.plots ?? []).map(item => ({ title: RunWords.plotTitle(item.y, item.x), feed: null, logY: false }))
                        AppButton {
                            id: exportButton
                            objectName: "exportButton"
                            text: qsTr("Export…")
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
                        inRun: root.going
                        onGoToBench: root.goTo("bench") // lint-ok: code, not shown
                    }
                    RunLogCard {
                        id: logCard
                        source: Run.log
                        visible: Run.state !== "idle"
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

    SeriesDialog {
        id: seriesDialog
        parameters: root.parameters
        onSubmitted: (parameter, text) => root.addSeries(parameter, text)
    }
}
