pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Layouts
import NanoApp.Theme
import NanoApp.Controls
import NanoApp.Bridge
import NanoApp.Screens

// The experiment's set-up, two numbered cards: 1 Connections (this experiment's roles, ends with Confirm
// connections) and 2 Set up the run (the parameters under their headings, About this run, what the run will do, and Start, Add to
// runs queue and Repeat as a series…). While a run goes both fold to thin rows that open read-only, and under
// them "＋ Queue another run" opens an amber copy for the next one. Reads `Run`; edits go to `Run`, and what only the
// page can do (Start, adding to the queue, the series dialog) goes out as a signal.
ColumnLayout {
    id: root
    required property var experiment
    required property var parameters
    required property string ref
    required property bool formLocked
    required property bool elsewhere
    required property bool queueable
    // a run of this experiment goes; one of it has ended
    required property bool going
    required property bool ended
    // what keeps Start off, held by a card: its red tag says it (`ExperimentState`)
    required property string setupReason
    required property string wiresReason
    required property string wiresAction
    // the series dialog has a numeric parameter to run over
    required property bool seriesEnabled
    // what is wrong with each field, in words
    readonly property var problemTexts: {
        const found = {}
        for (const name of Object.keys(Run.problems))
            found[name] = Messages.said(Run.problems[name])
        return found
    }
    readonly property var roles: root.experiment.roles ?? []
    // a list role's channels, in run order, go to the project's connections
    function saveList(role) {
        if (root.roles.find(item => item.name === role)?.shape === "list")
            ExperimentConnections.choose(role, (Run.picks[role] ?? []).map(pick => pick.channel).join(", "))
    }
    readonly property alias noLimitsDialog: noLimitsDialog
    readonly property bool wired: root.roles.length > 0
    readonly property var wiring: ExperimentConnections.roles
    // "gate → smu1 a (back gate) · drain → smu1 b (drain)": what plays each role
    readonly property string wiresSummary: ExperimentWords.wiresSummary(root.roles.map(role => {
        const candidates = root.wiring.find(item => item.name === role.name)?.candidates ?? []
        return { role: role.label, channels: (Run.picks[role.name] ?? []).map(pick => ({ channel: pick.channel, label: candidates.find(item => item.channel === pick.channel)?.label })) }
    }))
    // complete: every role has the channels it needs and the project's connections hold them (a channel
    // the instruments suggested but nobody chose is not saved yet)
    readonly property bool wiresReady: root.roles.every(role => {
        const picked = (Run.picks[role.name] ?? []).map(pick => pick.channel)
        if (picked.length < (role.shape === "optional" ? 0 : Math.max(1, role.min ?? 1)))
            return false
        if (picked.length === 0)
            return true
        const wired = root.wiring.find(item => item.name === role.name)
        return wired !== undefined && wired.how === "saved" && wired.choice === picked.join(", ")
    })
    // "Drain voltage 0.1 V · Gate sweep…": the form in one line
    readonly property string setupSummary: root.parameters.filter(item => !Run.hidden.includes(item.name) && item.kind !== "file")
        .map(item => qsTr("%1 %2").arg(item.label).arg(root.shownValue(Run.values[item.name]) + (item.unit ? " " + item.unit : ""))).join(" · ")
    // A value as a person reads it in the summary: a yes or no, not true or false.
    function shownValue(value: var): string {
        if (typeof value === "boolean")
            return value ? qsTr("yes") : qsTr("no")
        return String(value ?? "")
    }
    // Confirming the connections is page state: "auto" (confirmed while every role has a saved choice, as when
    // the page is opened again), "yes" once Confirm connections was pressed, "no" after Edit or a changed channel.
    property string confirmMode: "auto" // lint-ok: internal mode name, not shown
    readonly property bool confirmed: !root.wired || root.confirmMode === "yes" || (root.confirmMode === "auto" && root.wiresReady)
    // Start and Add to runs queue wait for it
    readonly property bool needsConfirm: root.wired && !root.confirmed
    // every role has the channels it needs
    readonly property bool picksComplete: root.roles.every(role => (Run.picks[role.name] ?? []).length >= (role.shape === "optional" ? 0 : Math.max(1, role.min ?? 1)))
    onRefChanged: root.confirmMode = "auto" // lint-ok: internal mode name, not shown
    function unconfirm() {
        root.confirmMode = "no" // lint-ok: internal mode name, not shown
    }
    // the choices are kept for the project (also the ones the instruments only suggested), then the card folds
    function confirm() {
        for (const role of root.roles) {
            if (role.shape === "list")
                root.saveList(role.name)
            else
                ExperimentConnections.choose(role.name, (Run.picks[role.name] ?? [])[0]?.channel ?? "")
        }
        root.confirmMode = "yes" // lint-ok: internal mode name, not shown
        root.connectionsConfirmed()
    }
    readonly property alias wires: wires
    readonly property alias paramsCard: setupBody.paramsCard
    readonly property alias detailsCard: setupBody.detailsCard
    readonly property alias connections: connections
    readonly property alias setup: setupSection
    readonly property alias startButton: startButton
    readonly property alias addToQueueButton: addToQueueButton
    readonly property alias addSeriesButton: addSeriesButton
    readonly property alias queueAnotherButton: queueAnotherButton
    readonly property alias confirmButton: confirmButton
    readonly property alias resetButton: resetButton
    readonly property alias confirmReasonLine: confirmReason
    readonly property alias nextRun: nextRun
    readonly property alias writesLine: setupBody.writesLine
    readonly property alias previewBox: setupBody.previewBox
    readonly property alias previewCount: setupBody.previewCount
    readonly property alias previewLines: setupBody.previewLines
    readonly property alias queueActions: queueActionsRow
    signal startRequested
    signal addToQueueRequested
    signal seriesRequested
    signal connectionsConfirmed
    signal actionRequested(string action)

    spacing: Theme.gridGap

    // 1 Connections: its own card. Confirm connections folds it to one row with an Edit button.
    ExperimentSection {
        id: connections
        visible: root.wired
        number: 1
        title: qsTr("Connections")
        summary: root.wiresSummary
        ready: root.picksComplete && root.confirmed
        held: root.confirmed ? "" : qsTr("Not confirmed")
        reason: root.wiresReason
        reasonAction: root.wiresAction
        folded: root.going || root.confirmed
        editable: !root.going
        Layout.alignment: Qt.AlignTop
        // the Edit button folds away: focus goes to Confirm, where the card is open again
        onReasonActionRequested: action => root.actionRequested(action)
        onEditRequested: {
            root.unconfirm()
            Qt.callLater(() => confirmButton.forceActiveFocus(Qt.TabFocusReason))
        }

        AppLabel {
            visible: ExperimentConnections.olderRolesNote
            objectName: "olderRolesNote"
            text: qsTr("This project's roles come from an older NanoApp: choose the channels again.")
            color: Theme.warning
            wrap: true
            Layout.fillWidth: true
            Layout.preferredWidth: 0
        }
        AppLabel {
            objectName: "connectionsNote"
            text: qsTr("Choose the channel that plays each role. Your choice is kept for next time.")
            role: "muted"
            wrap: true
            Layout.fillWidth: true
            Layout.preferredWidth: 0
        }
        ExperimentWires {
            id: wires
            roles: root.roles
            picks: Run.picks
            hidden: Run.hidden
            problems: Run.problems
            wiring: root.wiring
            noLimits: Instruments.noLimits
            instrumentsRoles: Instruments.kept.map(item => ({ channel: item.instrument + ":" + item.channel, kept: { value: item.value, unit: item.unit } }))
            locked: root.formLocked
            onAddRequested: (role, channel) => {
            root.unconfirm()
                Run.addPick(role, channel)
                root.saveList(role)
            }
            onRemoveRequested: (role, index) => {
            root.unconfirm()
                Run.removePick(role, index)
                root.saveList(role)
            }
            onMoveRequested: (role, from, to) => {
            root.unconfirm()
                Run.movePick(role, from, to)
                root.saveList(role)
            }
            onChannelChosen: (role, index, channel) => {
            root.unconfirm()
                if (root.roles.find(item => item.name === role)?.shape !== "list")
                    ExperimentConnections.choose(role, channel)
                Run.setPickChannel(role, index, channel)
                root.saveList(role)
            }
            onNoLimitsRequested: channel => noLimitsDialog.ask(channel)
            onSettingEdited: (role, index, name, value) => Run.setPickSetting(role, index, name, value)
            onAtEndEdited: (role, index, value) => Run.setPickAtEnd(role, index, value)
        }
        AppButton {
            id: confirmButton
            objectName: "confirmConnectionsButton"
            text: qsTr("Confirm connections")
            variant: "accent"
            enabled: root.picksComplete && !root.formLocked
            onClicked: root.confirm()
        }
    }
    // 2 Set up the run: its own card, apart from the connections.
    ExperimentSection {
        id: setupSection
        number: root.wired ? 2 : 1
        title: qsTr("Set up the run")
        summary: root.setupSummary
        ready: Object.keys(Run.problems).length === 0 && root.confirmed
        held: root.confirmed ? "" : ExperimentWords.confirmFirst()
        reason: root.setupReason
        folded: root.going
        Layout.alignment: Qt.AlignTop
        actions: AppButton {
            id: resetButton
            objectName: "defaultsButton"
            visible: !root.formLocked
            text: qsTr("↺ Reset to defaults")
            small: true
            onClicked: Run.defaults()
        }
        // while a run goes, the copy of the next one opens from the folded row
        foldedActions: AppButton {
            id: queueAnotherButton
            objectName: "queueAnotherButton"
            visible: root.going && !Run.nextOpen
            text: qsTr("＋ Queue another run")
            small: true
            enabled: root.queueable
            onClicked: root.openNext()
        }

        ExperimentSetup {
            id: setupBody
            experiment: root.experiment
            parameters: root.parameters
            ref: root.ref
            formLocked: root.formLocked
            onStartRequested: root.startRequested()
            onAddRequested: root.addToQueueRequested()
        }
        Rectangle {
            visible: !root.going
            implicitHeight: Theme.borderWidth
            color: Theme.divider
            Layout.fillWidth: true
        }
        // Start at the foot; the other ways than one run beside it.
        Flow {
            id: queueActionsRow
            objectName: "queueActions"
            visible: !root.going
            spacing: Theme.space3
            Layout.fillWidth: true
            Layout.preferredWidth: 0

            AppButton {
                id: startButton
                objectName: "startButton"
                visible: !root.going && !root.ended && !root.elsewhere && !Queue.on
                text: qsTr("Start")
                variant: "accent"
                large: true
                enabled: Run.canStart && !root.needsConfirm
                keys: [KeyLabels.ctrlEnter]
                onEnabledChanged: root.startReady()
                onVisibleChanged: root.startReady()
                onClicked: root.startRequested()
            }
            // while another experiment runs, the button in the title line is the way on: not two of them
            AppButton {
                id: addToQueueButton
                objectName: "addToQueueButton"
                visible: !root.elsewhere && !root.going
                text: qsTr("Add to runs queue")
                enabled: root.queueable && !root.needsConfirm
                keys: [KeyLabels.ctrlShiftEnter]
                onClicked: root.addToQueueRequested()
            }
            AppButton {
                id: addSeriesButton
                objectName: "addSeriesButton"
                visible: !root.going
                text: qsTr("Repeat as a series…")
                enabled: root.seriesEnabled
                onClicked: root.seriesRequested()
            }
            AppLabel {
                id: confirmReason
                objectName: "confirmReason"
                visible: root.needsConfirm && !root.going
                text: ExperimentWords.confirmFirst()
                color: Theme.warning
                height: startButton.height
                verticalAlignment: Text.AlignVCenter
            }
        }
    }

    ExperimentNext {
        id: nextRun
        visible: root.going && Run.nextOpen
        parameters: root.parameters
        headings: root.experiment.headings ?? []
        ref: root.ref
        problems: root.problemTexts
        queueable: root.queueable
        Layout.fillWidth: true
        onAddRequested: root.addNext()
        onCancelRequested: root.closeNext()
    }

    // Start can be pressed again: the page decides where the focus goes.
    signal startReadyRequested
    function startReady() {
        root.startReadyRequested()
    }
    function openNext() {
        nextRun.was = Object.assign({}, Run.values)
        Run.setNext(true)
    }
    // the copy is shut: what it changed goes back to what the run has
    function closeNext() {
        for (const name of Object.keys(nextRun.was)) {
            if (String(Run.values[name]) !== String(nextRun.was[name]))
                Run.setValue(name, nextRun.was[name])
        }
        Run.setNext(false)
    }
    function addNext() {
        root.addToQueueRequested()
        root.closeNext()
    }

    ExperimentNoLimits {
        id: noLimitsDialog
    }
}
