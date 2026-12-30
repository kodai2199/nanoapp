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
    readonly property var roles: (root.going ? Run.runForm.roles : null) ?? root.experiment.roles ?? []
    readonly property alias noLimitsDialog: connections.noLimitsDialog
    readonly property bool wired: root.roles.length > 0
    // "Drain voltage 0.1 V · Gate sweep…": the form in one line, or what the run going was started with
    readonly property var told: root.going ? Run.runForm : ({ values: Run.values, hidden: Run.hidden })
    readonly property string setupSummary: root.parameters.filter(item => !root.told.hidden.includes(item.name) && item.kind !== "file")
        .map(item => qsTr("%1 %2").arg(item.label).arg(root.shownValue(root.told.values[item.name]) + (item.unit ? " " + item.unit : ""))).join(" · ")
    // A value as a person reads it in the summary: a yes or no, not true or false.
    function shownValue(value: var): string {
        if (typeof value === "boolean")
            return value ? qsTr("yes") : qsTr("no")
        return String(value ?? "")
    }
    // Start and Add to runs queue wait for it (`Run.confirmed` is true with no roles)
    readonly property bool needsConfirm: !Run.confirmed
    // why Confirm is needed: an instrument that is another now is said by name
    readonly property string confirmWords: Run.replaced.code !== undefined ? Messages.said(Run.replaced) : ExperimentWords.confirmFirst()
    readonly property alias wires: connections.wires
    readonly property alias paramsCard: setupBody.paramsCard
    readonly property alias detailsCard: setupBody.detailsCard
    readonly property alias connections: connections
    readonly property alias setup: setupSection
    readonly property alias startButton: startButton
    readonly property alias addToQueueButton: addToQueueButton
    readonly property alias addSeriesButton: addSeriesButton
    readonly property alias queueAnotherButton: queueAnotherButton
    readonly property alias confirmButton: connections.confirmButton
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
    ConnectionsCard {
        id: connections
        visible: root.wired
        number: 1
        experiment: root.experiment
        locked: root.formLocked
        going: root.going
        reason: root.wiresReason
        reasonAction: root.wiresAction
        folded: root.going || Run.confirmed
        editable: !root.going
        Layout.alignment: Qt.AlignTop
        onReasonActionRequested: action => root.actionRequested(action)
        onConnectionsConfirmed: root.connectionsConfirmed()
    }
    // 2 Set up the run: its own card, apart from the connections.
    ExperimentSection {
        id: setupSection
        number: root.wired ? 2 : 1
        title: qsTr("Set up the run")
        summary: root.setupSummary
        ready: root.going || Object.keys(Run.problems).length === 0 && Run.confirmed
        held: root.going || Run.confirmed ? "" : root.confirmWords
        reason: root.setupReason
        folded: root.going
        typing: Queue.on && setupBody.detailsCard.notesField.field.activeFocus // a Start pressed there leaves it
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
            going: root.going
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
                spaceClicks: false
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
                enabled: root.seriesEnabled && !root.needsConfirm
                onClicked: root.seriesRequested()
            }
            AppLabel {
                id: confirmReason
                objectName: "confirmReason"
                visible: root.needsConfirm && !root.going
                text: root.confirmWords
                color: Theme.warning
                height: startButton.height
                verticalAlignment: Text.AlignVCenter
            }
        }
    }

    ExperimentNext {
        id: nextRun
        was: Run.nextWas
        held: Run.confirmed ? "" : root.confirmWords
        visible: root.going && Run.nextOpen
        parameters: root.parameters
        headings: root.experiment.headings ?? []
        ref: root.ref
        problems: root.problemTexts
        queueable: root.queueable
        Layout.fillWidth: true
        onAddRequested: root.addToQueueRequested()
        onCancelRequested: root.closeNext()
        onSheetRequested: Navigator.open("nextRun", {}) // lint-ok: a name or a code, not shown
    }

    // Start can be pressed again: the page decides where the focus goes.
    signal startReadyRequested
    function startReady() {
        root.startReadyRequested()
    }
    function openNext() {
        Run.setNext(true)
    }
    // the copy is shut: the bridge puts the run's form back
    function closeNext() {
        Run.setNext(false)
    }
}
