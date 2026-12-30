pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import NanoApp.Theme
import NanoApp.Controls
import NanoApp.Bridge

// "Next run · <experiment>": a side sheet from the right, opened from the runs queue's list ("Add another run…")
// on any page. It hosts the set-up of the experiment chosen in it and adds the run to the queue without leaving
// the page. On a narrow window it covers the page. Esc closes it.
//
// The set-up is a component given to it: `setup`, by default the experiment page's own (`ExperimentSetup`: the same
// headings, preview and fields). Its notes are the next run's. When a run goes, the form is its record: the
// bridge holds it aside, and puts it back once the sheet closes.
AppPopup {
    id: root
    objectName: "nextRunSheet"

    property Component setup: experimentSetup
    // What the last refusal of the queue said, and which add was asked for here.
    property string error
    // why the channels of the experiment on show cannot run, and the way out when the instruments hold it
    readonly property bool unready: Run.unready.code !== undefined
    readonly property bool unwired: Run.unready.code === "missing-role"
    readonly property bool narrow: root.parent ? root.parent.width < Theme.sidebarFoldBelow : false
    readonly property var choices: Experiments.offers.filter(offer => !Messages.has(offer.problem)).map(offer => ({ value: offer.ref, text: offer.name }))
    readonly property alias addButton: addButton
    readonly property alias closeButton: closeButton
    readonly property alias experimentBox: experimentBox
    readonly property alias body: body
    readonly property alias host: host
    readonly property alias connections: connections
    readonly property alias confirmButton: connections.confirmButton
    readonly property alias wires: connections.wires
    readonly property alias titleLabel: title
    readonly property alias errorLine: errorLine
    readonly property FocusReturn focusReturn: FocusReturn { popup: root }

    surfaceRadius: 0
    modal: true
    closePolicy: Popup.CloseOnEscape
    padding: Theme.space5
    x: root.parent ? root.parent.width - width : 0
    y: 0
    width: root.parent ? (root.narrow ? root.parent.width : Math.min(Math.round(root.parent.width / 2), Theme.sheetMaxWidth)) : Theme.finderWidth
    height: root.parent ? root.parent.height : implicitHeight

    // Add what the form says to the runs queue.
    function add(): void {
        root.error = ""
        Queue.add()
    }

    onAboutToShow: {
        root.error = ""
        focusReturn.save()
        Run.setSheet(true)
    }
    onOpened: experimentBox.forceActiveFocus(Qt.TabFocusReason)
    onAboutToHide: focusReturn.closing() // a note being typed is said as the focus goes
    onClosed: {
        Run.setSheet(false)
        focusReturn.restore(Qt.TabFocusReason)
    }

    Connections {
        target: Queue
        function onDone(action) {
            if (action === "add" && root.opened)
                root.close()
        }
        function onRefusedProblem(action, problem) {
            if (action === "add" && root.opened)
                root.error = ExperimentWords.queueRefusal(action, problem)
        }
    }
    // the card's refusals are said here too: the window's lines are behind the sheet
    Connections {
        target: Run
        function onRefusedProblem(action, problem) {
            if (action === "confirmConnections" && root.opened)
                root.error = Messages.said(problem)
        }
    }
    Connections {
        target: ExperimentConnections
        function onRefusedProblem(action, problem) {
            if (root.opened)
                root.error = Messages.said(problem)
        }
    }

    enter: Transition {
        NumberAnimation {
            property: "x"
            from: root.parent ? root.parent.width : 0
            to: root.parent ? root.parent.width - root.width : 0
            duration: Theme.durationNormal
        }
    }
    exit: Transition {
        NumberAnimation {
            property: "x"
            to: root.parent ? root.parent.width : 0
            duration: Theme.durationFast
        }
    }
    contentItem: ColumnLayout {
        spacing: Theme.space4
        Accessible.role: Accessible.Dialog
        Accessible.name: title.text

        AppLabel {
            id: title
            objectName: "nextRunTitle"
            text: qsTr("Next run · %1").arg(Run.experiment.name ?? "")
            role: "number"
            Layout.fillWidth: true
        }
        AppComboBox {
            id: experimentBox
            objectName: "nextRunExperiment"
            label: qsTr("Experiment")
            model: root.choices
            currentValue: Run.experiment.ref ?? ""
            onActivated: value => {
                if (value !== Run.experiment.ref)
                    Experiments.choose(value)
            }
            Layout.fillWidth: true
        }
        AppScroller {
            id: body
            objectName: "nextRunBody"
            clip: contentHeight > height
            contentHeight: hosted.implicitHeight
            Layout.fillWidth: true
            Layout.fillHeight: true
            Layout.minimumHeight: 0

            ColumnLayout {
                id: hosted
                width: body.width
                spacing: Theme.space4

                ConnectionsCard {
                    id: connections
                    visible: connections.roles.length > 0
                    number: 1
                    experiment: Run.experiment
                    folded: Run.confirmed
                    editable: true
                    reason: root.unwired ? Messages.saidShort(Run.unready) : ""
                    reasonAction: root.unwired ? ExperimentWords.startAction(Run.unready, false) : ""
                    onReasonActionRequested: {
                        root.close()
                        Shell.setSection("instruments") // lint-ok: a name or a code, not shown
                    }
                    onConnectionsConfirmed: {
                        root.error = ""
                        Qt.callLater(() => addButton.forceActiveFocus(Qt.TabFocusReason))
                    }
                }
                Loader {
                    id: host
                    objectName: "nextRunSetup"
                    Layout.fillWidth: true
                    sourceComponent: root.setup
                }
            }
        }
        AppMessageLine {
            id: errorLine
            objectName: "nextRunError"
            // Add waits for the card here: why the channels cannot run, before "Confirm first"
            text: root.error !== "" ? root.error : root.unready ? Messages.said(Run.unready) : !Run.confirmed ? (Run.replaced.code !== undefined ? Messages.said(Run.replaced) : ExperimentWords.confirmFirst()) : ""
        }
        RowLayout {
            spacing: Theme.space2
            Layout.alignment: Qt.AlignRight

            AppButton {
                id: closeButton
                objectName: "nextRunClose"
                text: qsTr("Close")
                onClicked: root.close()
            }
            AppButton {
                id: addButton
                objectName: "nextRunAdd"
                text: qsTr("Add to runs queue")
                variant: "accent"
                enabled: !Queue.busy && (Run.experiment.ref ?? "") !== "" && Run.confirmed
                onClicked: root.add()
            }
        }
    }

    // The set-up it hosts: the experiment page's own, for the experiment chosen here.
    Component {
        id: experimentSetup

        ExperimentSetup {
            nextRun: true
            onAddRequested: root.add()
        }
    }
}
