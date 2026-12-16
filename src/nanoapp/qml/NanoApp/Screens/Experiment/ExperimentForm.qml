pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Layouts
import NanoApp.Theme
import NanoApp.Controls
import NanoApp.Bridge
import NanoApp.Screens

// The experiment's set-up, in one box of two numbered sections: 1 Connections (this experiment's roles) and
// 2 Set up the run (the parameters under their headings, About this run, what the run will do, and Start, Add to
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
    // the series dialog has a numeric parameter to run over
    required property bool seriesEnabled
    // the set-up is at most this wide; Live is not capped
    readonly property int maxWidth: 1100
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
    // "gate → back gate · smu1 a · drain → drain · smu1 b": what plays each role
    readonly property string wiresSummary: root.roles.map(role => {
        const candidates = root.wiring.find(item => item.name === role.name)?.candidates ?? []
        const text = (Run.picks[role.name] ?? []).map(pick => ExperimentWords.channelText(pick.channel, candidates.find(item => item.channel === pick.channel)?.label)).join(", ")
        return qsTr("%1 → %2").arg(role.label).arg(text !== "" ? text : ExperimentWords.noPick())
    }).join(" · ")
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
    readonly property alias wires: wires
    readonly property alias paramsCard: setupBody.paramsCard
    readonly property alias detailsCard: setupBody.detailsCard
    readonly property alias connections: connections
    readonly property alias setup: setupSection
    readonly property alias startButton: startButton
    readonly property alias addToQueueButton: addToQueueButton
    readonly property alias addSeriesButton: addSeriesButton
    readonly property alias queueAnotherButton: queueAnotherButton
    readonly property alias nextRun: nextRun
    readonly property alias writesLine: setupBody.writesLine
    readonly property alias previewBox: setupBody.previewBox
    readonly property alias previewCount: setupBody.previewCount
    readonly property alias previewLines: setupBody.previewLines
    readonly property alias queueActions: queueActionsRow
    signal startRequested
    signal addToQueueRequested
    signal seriesRequested

    spacing: Theme.gridGap

    Rectangle {
        id: box
        implicitHeight: boxColumn.implicitHeight + Theme.space4 * 2
        radius: Theme.radiusLarge
        color: Theme.surfaceCard
        border.width: Theme.borderWidth
        border.color: Theme.divider
        Layout.fillWidth: true
        Layout.maximumWidth: root.maxWidth
        Layout.minimumWidth: 0
        Layout.alignment: Qt.AlignTop

        ColumnLayout {
            id: boxColumn
            x: Theme.space4
            y: Theme.space4
            width: parent.width - Theme.space4 * 2
            spacing: Theme.space4

            ExperimentSection {
                id: connections
                visible: root.wired
                number: 1
                title: qsTr("Connections")
                summary: root.wiresSummary
                ready: root.wiresReady
                folded: root.going

                AppLabel {
                    visible: ExperimentConnections.olderRolesNote
                    objectName: "olderRolesNote"
                    text: qsTr("This project's roles come from an older NanoApp: choose the channels again.")
                    color: Theme.warning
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
                        Run.addPick(role, channel)
                        root.saveList(role)
                    }
                    onRemoveRequested: (role, index) => {
                        Run.removePick(role, index)
                        root.saveList(role)
                    }
                    onMoveRequested: (role, from, to) => {
                        Run.movePick(role, from, to)
                        root.saveList(role)
                    }
                    onChannelChosen: (role, index, channel) => {
                        if (root.roles.find(item => item.name === role)?.shape !== "list")
                            ExperimentConnections.choose(role, channel)
                        Run.setPickChannel(role, index, channel)
                        root.saveList(role)
                    }
                    onNoLimitsRequested: channel => noLimitsDialog.ask(channel)
                    onSettingEdited: (role, index, name, value) => Run.setPickSetting(role, index, name, value)
                    onAtEndChosen: (role, index, atEnd) => Run.setPickAtEnd(role, index, atEnd)
                }
            }
            Rectangle {
                visible: root.wired
                implicitHeight: Theme.borderWidth
                color: Theme.divider
                Layout.fillWidth: true
            }
            ExperimentSection {
                id: setupSection
                number: root.wired ? 2 : 1
                title: qsTr("Set up the run")
                summary: root.setupSummary
                ready: Object.keys(Run.problems).length === 0
                folded: root.going

                ExperimentSetup {
                    id: setupBody
                    experiment: root.experiment
                    parameters: root.parameters
                    ref: root.ref
                    formLocked: root.formLocked
                    onStartRequested: root.startRequested()
                    onAddRequested: root.addToQueueRequested()
                }
                // Start at the foot; the other ways to more than one run beside it.
                Flow {
                    id: queueActionsRow
                    objectName: "queueActions"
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
                        enabled: Run.canStart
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
                        enabled: root.queueable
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
                }
                // A run goes: the set-up is read-only, and a copy of it for the next run opens below.
                AppButton {
                    id: queueAnotherButton
                    objectName: "queueAnotherButton"
                    visible: root.going && !Run.nextOpen
                    text: qsTr("＋ Queue another run")
                    enabled: root.queueable
                    onClicked: root.openNext()
                }
            }
        }
    }
    ExperimentNext {
        id: nextRun
        visible: root.going && Run.nextOpen
        parameters: root.parameters
        ref: root.ref
        problems: root.problemTexts
        queueable: root.queueable
        Layout.fillWidth: true
        Layout.maximumWidth: root.maxWidth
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
