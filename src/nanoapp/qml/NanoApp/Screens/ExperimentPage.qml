pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import QtQml
import NanoApp.Theme
import NanoApp.Controls
import NanoApp.Bridge

// An experiment's page, one column in the order of the work: 1 Connections and 2 Set up the run, two cards (the
// roles and Confirm connections; the parameters under their headings, About this run, what the run will do, Start), 3 Live (the plot and
// the readings), then the Log and the runs queue. While a run goes the cards fold to thin rows and Pause and Stop
// are in the title line. Reads `Run` (the form, what is wrong, why it cannot start) and `Instruments` (readings); typing goes to
// `Run.setValue` at once and fields never take their text from the list of declared parameters, so the caret
// stays where it is when `values` and `problems` come back. Esc (the frame) goes back to the list. Part C of
// step 9 drives the same page during and after a run.
ScreenPage {
    id: root
    objectName: "experimentPage"

    // what the page knows from Run and Queue
    readonly property var experiment: pageInfo.experiment
    readonly property var parameters: pageInfo.parameters
    readonly property string ref: pageInfo.ref
    readonly property bool going: pageInfo.going
    // What was refused last: `{queue: false, action, problem}` (the problem as the bridge says it, with its
    // words in every language) or, from the queue, `{queue: true, action, problem}`; null when nothing is.
    // Kept apart from the message, so the message is said again in the app's language when it is switched.
    property var refused: null
    readonly property string message: root.refused === null ? "" : root.refused.queue
        ? ExperimentWords.queueRefusal(root.refused.action, root.refused.problem)
        : ExperimentWords.pageRefusal(root.refused.action, root.refused.problem)
    // The red message says what the line under Start already says (the same cause, as the line has it): once is enough.
    // The line stays: it has the way out ("Go to the instruments"), and it goes when the cause does.
    readonly property bool saysItTwice: root.refused !== null && !root.refused.queue && pageInfo.noteShown
        && root.message === ExperimentWords.couldNotStart(pageInfo.line.text)
    // Dropped after the change settles: clearing it inside would be a binding loop.
    onSaysItTwiceChanged: if (root.saysItTwice) Qt.callLater(() => { if (root.saysItTwice) root.refused = null })
    // What the last export wrote, said quietly under the result line until a run begins.
    property string exportNote
    // What the run's buttons show: set once, in `onGoingChanged`, after the focus is read there.
    property bool showGoing: false
    // The run ended with the focus on Pause or Stop and Start has not taken it yet.
    property bool focusPending: false
    // the first field takes the focus as the page opens: the page stays at its top, not scrolled to it
    property bool settling: false
    // The experiment whose page is wanted with Start in focus (the Overview's "Use these parameters"): `focusPending` once it is open.
    property string startFor: ""
    // Where the focus waits meanwhile: Start takes it from there, and only from there.
    property Item parkedOn: null
    // crumb "Experiments": way back, first in Tab order.
    readonly property Item backButton: header.backButton
    readonly property Item firstItem: backButton
    // the Start in use: at the foot of the set-up, and after a run Start again in the title line
    readonly property Item startItem: header.startButton.visible ? header.startButton : form.startButton
    readonly property Item lastItem: side.logCard.visible ? side.logCard.lastItem : side.plotCard.plotItem
    readonly property string projectName: Shell.project.split("/").join(" / ")
    readonly property bool overlayOpen: dialogs.overlayOpen
    readonly property alias body: body
    readonly property alias columnFrame: columnFrame
    readonly property alias header: header
    readonly property alias form: form
    readonly property alias side: side
    readonly property alias messageLine: messageLine
    readonly property alias awakeLine: awakeLine
    readonly property alias paramsCard: form.paramsCard
    readonly property alias wiresCard: form.wires
    readonly property alias logCard: side.logCard
    readonly property alias dialogs: dialogs
    readonly property alias details: form.detailsCard
    readonly property alias plotCard: side.plotCard
    readonly property bool inField: root.focused !== null && root.focused.cursorPosition !== undefined
    readonly property int pad: Theme.space2
    // What the status line says: Esc and the sections are the window's keys, the others this page's.
    readonly property var hints: root.keys.hints
    // The window's keys, to name them in `keys`.
    property var windowActions

    // Where the outputs of a paused run stay: roles it uses, first reading number.
    readonly property var pausedRoles: side.pausedRoles
    signal back
    signal goTo(string section)
    signal enterSidebar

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
        // While a run goes, or the queue holds the form between two runs, no field takes
        // focus: a late window settle must not let a key meant for navigation edit a parameter.
        if (root.going) {
            header.stopButton.forceActiveFocus(reason ?? Qt.TabFocusReason)
            return true
        }
        // the gap of this page's own queue: its run ended and the next is not there yet (not another page's)
        if (root.focusPending || (Queue.on && pageInfo.afterRun && !root.startItem.visible)) {
            root.focusPending = true
            root.settleAfterRun()
            return true
        }
        const first = root.named(form.paramsCard, "parameterInput") // lint-ok: an item's name, not shown
            ?? root.named(form.detailsCard, "runNameInput") // lint-ok: an item's name, not shown
        const target = first ?? backButton
        root.settling = true
        target.forceActiveFocus(reason ?? Qt.TabFocusReason)
        root.settling = false
        // a page that ran stays where the person left it (the window asks for focus when a list changed)
        if (!pageInfo.afterRun)
            body.contentY = 0
        return true
    }

    function pauseOrResume() {
        if (Run.view.state === "paused")
            Run.resume()
        else if (pageInfo.canPause)
            Run.pause()
    }

    // The first result action, else Back: where the focus waits for Start.
    function parkItem() {
        for (const item of [side.exportButton, side.showButton, header.openInRunsButton]) {
            if (item.visible && item.enabled)
                return item
        }
        return backButton
    }

    // The focus goes to `item` and the page does not scroll to it (a run ended: the view stays where the person is).
    function focusStill(item) {
        root.settling = true
        item.forceActiveFocus(Qt.TabFocusReason)
        root.settling = false
    }

    // The run ended with the focus on its buttons (gone now): it goes to Start, or waits
    // on a result action until Start can have it.
    function settleAfterRun() {
        if (!root.focusPending)
            return
        if (root.startItem.visible && root.startItem.enabled) {
            root.focusPending = false
            root.parkedOn = null
            root.focusStill(root.startItem)
            return
        }
        root.parkedOn = root.parkItem()
        root.focusStill(root.parkedOn)
    }

    // Start is there and can be pressed: it takes the focus if it waits, or if there is
    // none; a user who moved on keeps the place.
    function startReady() {
        if (!root.focusPending || !root.startItem.visible || !root.startItem.enabled)
            return
        const now = root.focused
        const inOverlay = now !== null && Tree.holds(Overlay.overlay, now) // the queue's list: the user is there
        if (!inOverlay && (now === root.parkedOn || !now || now === root || !now.visible || !now.enabled))
            root.focusStill(root.startItem)
        root.focusPending = false
        root.parkedOn = null
    }

    // The queue's buttons: a run that starts takes the focus from them (they do not lock, but the run is what the keys serve now).
    readonly property var queueActions: ["addToQueueButton", "addSeriesButton", "runQueueButton", "continueButton"] // lint-ok: items' names, not shown

    // Start was pressed and went with the run, or the focus sat in the form that is locked now:
    // it is on the page itself or on something dead (where Tab does not move), so it goes to Stop, the
    // button a run always has. From the form, when the queue started it, to the folded row's button instead: a space
    // meant for a field or a switch must not land on Stop.
    function keepFocusInRun(atStart) {
        if (root.going && root.activeFocus && (root.focused === root || (root.focused && (!root.focused.visible || !root.focused.enabled || Tree.holds(form.paramsCard, root.focused) || Tree.holds(form.wires, root.focused) || (atStart === true && root.queueActions.includes(root.focused.objectName)))))) {
            // read first: the move itself says the focus is no longer in the form
            const fromForm = root.wasInForm, target = root.runItem
            root.focusStill(target)
            // taken off a field or a choice: a space typed for it does nothing here
            if (fromForm && (Queue.on || root.startedFromField))
                root.spaceWaitsOn = target
        }
    }
    // where the app put the focus, off the form: until the person moves it or clicks
    property Item spaceWaitsOn: null
    property bool wasInForm: false
    // the run that goes was started by a key typed in the form
    property bool startedFromField: false
    readonly property Item runItem: root.wasInForm && Queue.on ? form.setup.toggle : header.stopButton

    // this run's page in Runs: the record is read there
    function openInRuns() {
        Runs.openLinked(Run.view.folder) // it may have been moved to another project since
        root.goTo("runs") // lint-ok: code, not shown
    }

    // The notes are kept first, then the run starts (a refusal comes back through `Run.refused`).
    function start() {
        root.refused = null
        form.detailsCard.commit(true)
        // one instruments: while another experiment runs, Start waits and the form goes to the queue
        if (pageInfo.elsewhere)
            Queue.add()
        else if (!root.going) {
            root.startedFromField = root.wasInForm
            Run.start()
        }
    }

    // The form as it stands (notes kept first) goes to the end of the queue; a refusal comes
    // back through `Queue.refused`.
    // One entry for each value of one parameter; the notes first, as for one entry.
    function addSeries(parameter, text, waitBetween, settle) {
        root.refused = null
        form.detailsCard.commit(true)
        Queue.addSeries(parameter, text, waitBetween, settle)
    }

    // The waiting runs `ids` replaced by one block per value.
    function repeatSeries(ids, parameter, text, waitBetween, settle) {
        root.refused = null
        Queue.repeatSeries(ids, parameter, text, waitBetween, settle)
    }
    function addToQueue() {
        root.refused = null
        form.detailsCard.commit(true)
        Queue.add()
    }

    // The line's way out.
    function act(action) {
        if (action === "instruments" || action === "refresh") {  // Refresh is on the Instruments page
            root.goTo("instruments") // lint-ok: code, not shown
        } else if (action === "open") {
            Experiments.open(root.experiment.ref)
        } else if (action === "zero") {
            Instruments.zero()
        } else if (action === "prepare") {
            Experiments.prepare(root.experiment.ref)
        } else if (action === "cancel") {
            Experiments.cancelPrepare(root.experiment.ref)
        } else if (action === "run") {
            const name = pageInfo.blocker.facts.experiment
            Experiments.open(Experiments.offers.find(item => item.name === name)?.ref ?? (Run.runRef !== "" ? Run.runRef : root.experiment.ref))
        }
    }


    // body shows the focused control: the page scrolls to it.
    function reveal(item) {
        if (!root.settling && item?.visible)
            body.reveal(item, Theme.space3)
    }

    // When a run starts the page scrolls by the least amount that shows the whole Live card with a margin under it
    // (its top, when the card is taller than the view). Nothing else scrolls the page for the run: `followLive` keeps the
    // card there while the layout settles (the cards above fold, the readings come) and, when the run ends, keeps it where
    // it was on the screen (the cards above unfold). The person's own scroll ends that, and so does the next run's start.
    property bool followLive: false
    // where the card's top is in the view, when a run has ended; NaN: the least scroll that shows all of it
    property real liveAt: NaN
    // the page's own move (or the layout's, which may clamp it) is under way: not the person's scroll
    property bool pageMoves: false
    // the layout changed the content's or the view's size (Flickable may have moved the page to keep it in bounds)
    property bool laidOut: false
    property real laidHeight: 0
    property real laidView: 0
    function laidNow(moved) {
        root.laidHeight = body.contentHeight
        root.laidView = body.height
        root.laidOut = moved
        if (moved)
            Qt.callLater(() => root.laidOut = false)
    }
    // Where the page must be for this layout: from the top, never from where the page was (a larger scroll held from the
    // cards still folding would stay, and show the Log card)
    function showLive() {
        const card = side.liveCard
        const top = card.mapToItem(column, 0, 0).y + column.y
        const room = body.height
        const most = Math.max(0, body.contentHeight - room)
        const fits = card.height + Theme.space3 <= room
        const to = !isNaN(root.liveAt) ? top - root.liveAt
            : fits ? Math.max(0, top + card.height + Theme.space3 - room) : top
        root.pageMoves = true
        body.contentY = Math.min(most, Math.max(0, to))
        root.pageMoves = false
    }
    Connections {
        target: body
        function onContentYChanged() {
            // Flickable moves the page to keep it in bounds when a size changes, before or after it says so
            if (!root.pageMoves && !root.laidOut && body.contentHeight === root.laidHeight && body.height === root.laidView)
                root.followLive = false
        }
        function onContentHeightChanged() {
            root.laidNow(true)
            if (root.followLive)
                root.showLive()
            else if (form.setup.typing) // what grows above the notes being typed (the run's plan) does not push them away
                Qt.callLater(() => root.reveal(root.focused))
        }
        function onHeightChanged() {
            root.laidNow(true)
            if (root.followLive)
                root.showLive()
        }
    }
    Connections {
        target: side.liveCard
        function onYChanged() {
            if (root.followLive)
                root.showLive()
        }
        function onHeightChanged() {
            if (root.followLive)
                root.showLive()
        }
    }
    onFocusedChanged: {
        if (root.focused !== root.spaceWaitsOn)
            root.spaceWaitsOn = null
        if (root.focused && root.focused !== root)
            root.wasInForm = [form.paramsCard, form.wires, form.detailsCard, form.setup.toggle, form.connections.toggle].some(item => Tree.holds(item, root.focused))
                || (root.wasInForm && Queue.on && !root.going) // between two runs the focus moves by itself
        if (!Tree.byMouse(root.focused))
            root.reveal(root.focused)
    }
    // a row that grows under the focus (a queue row shows its keys line) is shown whole again
    Connections {
        target: root.focused
        ignoreUnknownSignals: true
        function onHeightChanged() {
            root.reveal(root.focused)
        }
    }
    onRefChanged: {
        root.focusPending = root.startFor !== "" && root.startFor === root.ref
        root.startFor = ""
        root.parkedOn = null
        body.contentY = 0
    }
    onGoingChanged: {
        if (root.going) {
            root.followLive = !form.setup.typing // the notes being typed stay in sight
            root.liveAt = NaN
            root.laidNow(false)
            if (root.followLive)
                root.showLive()
            root.exportNote = ""
            root.showGoing = true
            // the gap between two runs of the queue: the focus waited
            if (root.focusPending && root.parkedOn && root.focused === root.parkedOn)
                root.focusStill(root.runItem)
            root.focusPending = false
            root.parkedOn = null
            Qt.callLater(root.keepFocusInRun, true)
        } else {
            root.startedFromField = false
            // the view stays where it is: a card the person sees keeps its place on the screen as the cards above unfold
            const at = side.liveCard.mapToItem(column, 0, 0).y + column.y - body.contentY
            root.liveAt = at
            root.laidNow(false)
            root.followLive = true
            // decided once, while Pause and Stop are still shown
            const had = Tree.holds(header.goingRow, root.focused)
            root.showGoing = false
            if (had) {
                root.focusPending = true
                root.settleAfterRun()
            }
        }
    }
    onVisibleChanged: if (visible) root.refused = null
    Item { // sees every press and takes none
        objectName: "pressWatcher"
        anchors.fill: parent
        z: 1
        PointHandler { onActiveChanged: if (active) root.spaceWaitsOn = null }
    }
    Component.onCompleted: {
        root.showGoing = root.going
    }

    Connections {
        target: Run
        function onRefusedProblem(action, problem) {
            if (action === "start")
                root.startedFromField = false
            if (ExperimentWords.pageRefusal(action, problem) !== "")
                root.refused = { queue: false, action: action, problem: problem }
        }
        // a refusal is about the form it was said of: an edit takes it back
        function onValuesChanged() { root.refused = null }
        function onDone(action, detail) {
            if (action === "export")
                root.exportNote = RunWords.done(action, detail)
        }
        function onPlotChanged() { if (pageInfo.mine) side.plotCard.choose(Run.plot) }
    }
    Connections {
        target: Queue
        // the hold after this run asked or undone: its button is gone, the focus goes on to Stop
        function onHoldAfterChanged() { Qt.callLater(root.keepFocusInRun) }
        // An entry taken into the form: the first field is next to type in.
        function onDone(action) {
            if (action === "edit")
                Qt.callLater(root.focusMain)
            // the copy for the next run is in the queue (the sheet's own closes by itself)
            if (action === "add" && root.going && Run.nextOpen && !Run.sheetOpen)
                Run.setNext(false)
        }
        function onRefusedProblem(action, problem) {
            root.refused = { queue: true, action: action, problem: problem }
        }
    }

    // The keys of the page (the footer tells them). A key a text field uses never gets here (the field
    // takes it). Space is a shortcut, so it pauses also with a button in focus (Stop would take it for
    // its own click): off a text field (and Qt gives no key to a shortcut under an open dialog or
    // menu), so a space typed in the Notes is text. A key held down repeats: its repeats are taken and do nothing (a held
    // Ctrl+Enter must not start runs). Ctrl+H and Alt+1 .. Alt+9 (a plot) work also in a text field (Notes,
    // which would type the digit): shortcuts, not keys.
    readonly property AppActions keys: AppActions {
        objectName: "experimentPageActions"
        inherit: root.windowActions
        actions: [
            { id: "queue", key: "Ctrl+Shift+Return", label: qsTr("add to queue"), run: () => root.addToQueue() }, // lint-ok: keys and ids, not shown: Ctrl+Shift+Return, queue
            { id: "start", key: "Ctrl+Return", label: qsTr("start"), run: () => root.start() }, // lint-ok: keys and ids, not shown: Ctrl+Return, start
            { id: "export", key: "Ctrl+E", label: qsTr("export"), enabled: pageInfo.afterRun && pageInfo.kept, run: () => dialogs.exportMenu.openAt(side.exportButton, Qt.point(0, side.exportButton.height)) }, // lint-ok: keys and ids, not shown: Ctrl+E, export
            { id: "stop", key: "Ctrl+.", label: qsTr("stop"), enabled: root.going, run: () => Run.stop() }, // lint-ok: keys and ids, not shown: Ctrl+., stop
            { id: "pause", key: "Space", label: Run.view.state === "paused" ? qsTr("resume") : qsTr("pause"), global: true, enabled: root.visible && root.going && !root.inField, shown: root.going, run: () => root.spaceWaitsOn === null && root.pauseOrResume() }, // lint-ok: keys and ids, not shown: Space, pause
            { id: "hold", key: "Ctrl+H", label: pageInfo.holdAfterShown ? qsTr("hold after") : qsTr("undo hold"), global: true, enabled: root.visible && (pageInfo.holdAfterShown || pageInfo.holdsAfterShown), run: () => Queue.setHoldAfter(pageInfo.holdAfterShown) } // lint-ok: keys and ids, not shown: Ctrl+H, hold
        ].concat(Array.from({ length: 9 }, (_, index) => ({
            id: "plot-" + (index + 1), key: "Alt+" + (index + 1), silent: true, global: true, // lint-ok: an action id and a key, not shown
            enabled: root.visible && pageInfo.runPlots.length > 1, run: () => side.plotCard.choose(index)
        })))
        set: root.going ? "going" : pageInfo.elsewhere ? "elsewhere" : pageInfo.afterRun ? "afterRun" : "ready" // lint-ok: names, not shown
        sets: ({
            "going": ["pause", "stop", "hold", { ids: ["section-1", "section-2", "section-3"], label: qsTr("sections") }], // lint-ok: keys and ids, not shown: going, hold, pause, section-1, section-2, section-3, stop
            "elsewhere": [...(pageInfo.queueable ? [{ ids: ["start"], label: qsTr("add to queue") }] : []), { ids: ["back"], label: qsTr("all experiments") }, // lint-ok: keys and ids, not shown: elsewhere
                          { ids: ["section-1", "section-2", "section-3"], label: qsTr("sections") }], // lint-ok: keys and ids, not shown: section-1, section-2, section-3
            "afterRun": ["start", "export", { ids: ["back"], label: qsTr("all experiments") }, // lint-ok: keys and ids, not shown: afterRun, export, start
                         { ids: ["section-1", "section-2", "section-3"], label: qsTr("sections") }], // lint-ok: keys and ids, not shown: section-1, section-2, section-3
            "ready": ["start", "queue", { ids: ["back"], label: qsTr("all experiments") }, // lint-ok: keys and ids, not shown: queue, ready, start
                      { ids: ["section-1", "section-2", "section-3"], label: qsTr("sections") }] // lint-ok: keys and ids, not shown: section-1, section-2, section-3
        })
    }
    Keys.onPressed: event => { event.accepted = root.keys.handle(event) }


    AppColumn {
        id: columnFrame
    }

    // Where the other screens put theirs: the width and place come from `columnFrame`, the column starts
    // `contentPadding` under the top.
    ColumnLayout {
        id: frame
        spacing: 0
        x: columnFrame.columnX
        y: Theme.contentPadding
        width: columnFrame.columnWidth
        height: root.height - Theme.contentPadding

        ExperimentHeader {
            id: header
            prevItem: root.prevItem
            info: pageInfo
            experiment: root.experiment
            showGoing: root.showGoing
            pausedRoles: root.pausedRoles
            projectName: root.projectName
            pageWidth: root.width
            Layout.fillWidth: true
            Layout.bottomMargin: Theme.space5
            onBackRequested: root.back()
            onStartRequested: root.start()
            onStartReadyRequested: root.startReady()
            onOpenInRunsRequested: root.openInRuns()
            onPauseRequested: root.pauseOrResume()
            onActionRequested: action => root.act(action)
        }
        AppMessage {
            id: messageLine
            objectName: "experimentMessage"
            visible: root.message !== ""
            tone: "error"
            text: root.message
            closeLabel: qsTr("Close")
            onClosed: root.refused = null
            Layout.fillWidth: true
            Layout.bottomMargin: Theme.space3
        }
        AppLabel {
            id: awakeLine
            objectName: "awakeLine"
            visible: pageInfo.mine && !!Run.view.awake
            text: Run.view.awake ?? ""
            role: "detail"
            color: Theme.textSecondary
            wrap: true
            Layout.fillWidth: true
            Layout.bottomMargin: Theme.space3
        }
        AppScroller {
            id: body
            contentHeight: column.height + column.y * 2
            Layout.fillWidth: true
            Layout.fillHeight: true
            Layout.leftMargin: -root.pad
            Layout.rightMargin: -root.pad

            ColumnLayout {
                id: column
                x: root.pad
                y: root.pad
                width: body.width - root.pad * 2
                // at least as tall as the window shows, so the plot takes what the other cards leave
                height: Math.max(implicitHeight, body.height - root.pad * 2)
                spacing: Theme.gridGap

                ExperimentForm {
                    id: form
                    experiment: root.experiment
                    parameters: root.parameters
                    ref: root.ref
                    formLocked: pageInfo.formLocked
                    elsewhere: pageInfo.elsewhere
                    queueable: pageInfo.queueable
                    going: root.going
                    ended: pageInfo.ended
                    setupReason: pageInfo.setupReason
                    wiresReason: pageInfo.wiresReason
                    wiresAction: pageInfo.wiresAction
                    seriesEnabled: dialogs.seriesDialog.numeric.length > 0
                    Layout.fillWidth: true
                    Layout.minimumWidth: 0
                    Layout.alignment: Qt.AlignTop
                    onStartRequested: root.start()
                    onAddToQueueRequested: root.addToQueue()
                    onStartReadyRequested: root.startReady()
                    onActionRequested: action => root.act(action)
                    onSeriesRequested: dialogs.askSeries([])
                    // the Confirm button folds away: the first field takes the focus (Start, when it has it)
                    onConnectionsConfirmed: Qt.callLater(() => {
                        if (!root.startItem.activeFocus)
                            root.focusMain()
                    })
                }
                ExperimentSide {
                    id: side
                    info: pageInfo
                    experiment: root.experiment
                    showGoing: root.showGoing
                    exportNote: root.exportNote
                    number: form.wired ? 3 : 2
                    windowHeight: Window.window ? Window.window.height : root.height
                    viewHeight: body.height
                    Layout.fillWidth: true
                    Layout.minimumWidth: 0
                    Layout.fillHeight: true
                    Layout.minimumHeight: Theme.cardMinWidth
                    onExportRequested: dialogs.exportMenu.openAt(side.exportButton, Qt.point(0, side.exportButton.height))
                    onCopyRequested: text => Clipboard.copy(text)
                }
            }
        }
    }

    ExperimentState {
        id: pageInfo
        needsConfirm: form.needsConfirm
    }

    ExperimentDialogs {
        id: dialogs
        parameters: root.parameters
        anchors.fill: parent
        onSeriesAdded: (parameter, text, waitBetween, settle) => root.addSeries(parameter, text, waitBetween, settle)
        onSeriesRepeated: (ids, parameter, text, waitBetween, settle) => root.repeatSeries(ids, parameter, text, waitBetween, settle)
    }
}
