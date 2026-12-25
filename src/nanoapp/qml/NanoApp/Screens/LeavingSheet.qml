pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import NanoApp.Theme
import NanoApp.Controls
import NanoApp.Bridge

// The way out of a project (or the window's close button) while a run goes or entries wait:
// asks first (`Run.leaving` "asking"), then shows the run being stopped ("stopping", with a
// "Leave anyway" once `Run.leaveCanForce`), and a run that would not end ("stuck"). When the run
// has ended the sheet goes away and the outputs-to-zero sheet (ZeroingSheet) takes over. After
// a forced way out it says what was left behind. It cannot be dismissed by a click outside.
AppDialog {
    id: root
    objectName: "leavingSheet"

    // What is shown: the last state of `Run.leaving` (kept while the sheet fades out), or "left".
    property string mode: ""
    // The question as it was last asked (`Run.leaveFacts` is empty again once it is answered).
    property var facts: ({})
    // What the forced way out left behind: the `abandoned` problem as the bridge says it, its facts
    // `{title, workers, instruments, notSafe}`.
    property var behind: ({})
    readonly property var behindFacts: root.behind.facts ?? ({})
    property bool behindOpen: false
    readonly property bool asking: root.mode === "asking"
    readonly property bool stopping: root.mode === "stopping"
    readonly property bool stuck: root.mode === "stuck"
    readonly property bool left: root.mode === "left"
    readonly property bool running: root.facts.running === true
    readonly property bool refresh: root.facts.refresh === true
    readonly property int waiting: root.facts.waiting ?? 0
    readonly property var keptRows: root.facts.kept ?? []
// The plugin a Git job is changing while the window is being closed ("" when none).
readonly property string changing: root.facts.changing ?? ""
    readonly property var unsavedNotes: root.facts.notes ?? []
    readonly property bool needed: Run.leaving !== "" || root.behindOpen
    // The channels the instruments hold, which the leave makes safe, with the readings going down.
    readonly property var used: Instruments.held

    function reading(entry): string {
        return (Instruments.readings[entry.channel] ?? []).filter(item => item.value !== "–").map(item => item.value + " " + item.unit).join(" · ")
    }

    function show() {
        if (!root.opened)
            root.open()
    }

    title: root.left ? qsTr("The project was closed")
        : root.stuck ? qsTr("The run would not end")
        : root.stopping ? qsTr("Stopping the run…")
        : root.refresh ? qsTr("Refresh the instruments now?") : qsTr("Leave now?")
    closePolicy: root.asking || root.left ? Popup.CloseOnEscape : Popup.NoAutoClose
    // Never on "Leave anyway" (the danger button): where it is offered the focus starts on the sheet itself
    // and the user Tabs to it; Enter on the sheet does nothing.
    initialFocus: root.left ? closeButton : root.asking ? stayButton : root.contentItem
    width: parent ? Math.min(Theme.finderWidth, parent.width - Theme.space6 * 2) : Theme.finderWidth
    onNeededChanged: {
        // `visible`, not `opened`: a close asked while the sheet still fades in must not be lost.
        if (needed)
            show()
        else if (visible)
            close()
    }
    Component.onCompleted: if (needed) show()

    Connections {
        target: Run
        function onLeavingChanged() {
            if (Run.leaving !== "") {
                root.mode = Run.leaving
                root.behindOpen = false
                root.focusFirst()
            }
        }
        function onLeaveFactsChanged() {
            if (Run.leaving !== "")
                root.facts = Run.leaveFacts
        }
        function onRefusedProblem(action, problem) {
            if (action !== "leaveAnyway" || problem.code !== "abandoned")
                return
            root.behind = problem
            root.mode = "left"  // lint-ok: a code of the sheet's mode, not shown
            root.behindOpen = true
            root.show()
            root.focusFirst()
        }
    }
    // Stay: the project stays as it is, and so does an update that waited for the answer.
    function stay() {
        Run.leaveStay()
        Health.cancelUpdate()
    }

    // Esc closes the sheet while it asks: that is Stay.
    Connections {
        target: root
        function onAboutToHide() {
            if (Run.leaving === "asking")
                root.stay()
        }
        function onClosed() {
            root.behindOpen = false
        }
    }

    // A button that goes away or comes takes the focus it had to the one the new state wants.
    function focusFirst() {
        Qt.callLater(() => {
            if (!root.opened)
                return
            const target = root.left ? closeButton : root.asking ? stayButton : root.contentItem
            if (target && target.visible)
                target.forceActiveFocus(Qt.TabFocusReason)
        })
    }

    AppLabel {
        objectName: "leavingRun"
        visible: root.asking && root.running
        text: ExperimentWords.leaveRun(root.facts.title ?? "")
        wrap: true
        Layout.fillWidth: true
    }
    AppLabel {
        objectName: "leavingQueue"
        visible: root.asking && root.waiting > 0
        text: ExperimentWords.leaveQueue(root.waiting)
        wrap: true
        Layout.fillWidth: true
    }
    AppLabel {
        objectName: "leavingQueueOn"
        visible: root.asking && !root.running && root.facts.queueOn === true
        text: ExperimentWords.leaveQueueOn()
        wrap: true
        Layout.fillWidth: true
    }
    AppLabel {
        objectName: "leavingNotes"
        visible: root.asking && root.unsavedNotes.length > 0
        text: ExperimentWords.leaveNotes(root.unsavedNotes)
        wrap: true
        Layout.fillWidth: true
    }
    AppLabel {
        visible: root.asking && root.changing !== ""
        text: ExperimentWords.leaveChanging(root.changing)
        wrap: true
        Layout.fillWidth: true
    }
    AppLabel {
        objectName: "leavingKept"
        visible: root.asking && root.keptRows.length > 0
        text: ExperimentWords.leaveKept(root.keptRows.length, root.refresh)
        wrap: true
        Layout.fillWidth: true
    }
    Repeater {
        model: root.asking ? root.keptRows : []

        AppLabel {
            required property var modelData

            objectName: "leavingKeptRow"
            text: ExperimentWords.leaveKeptRow(modelData)
            color: Theme.textSecondary
            font.features: Theme.tabularDigits
            Layout.fillWidth: true
        }
    }
    AppLabel {
        objectName: "leavingState"
        visible: root.stopping
        text: RunWords.going(Run.view.state)
        color: Theme.textSecondary
        Layout.fillWidth: true
    }
    AppLabel {
        objectName: "leavingReason"
        visible: root.stuck
        text: Messages.said(Run.leaveReason)
        color: Theme.danger
        wrap: true
        Layout.fillWidth: true
    }
    Repeater {
        model: root.stopping || root.stuck ? root.used : []
        RowLayout {
            id: row
            objectName: "leavingRow"
            required property var modelData
            spacing: Theme.space3
            Layout.fillWidth: true
            AppStateDot {
                status: "idle"
                text: InstrumentsWords.heldName(row.modelData)
                Layout.fillWidth: true
            }
            AppLabel {
                objectName: "leavingReading"
                text: root.reading(row.modelData)
                color: Theme.textMuted
                font.features: Theme.tabularDigits
            }
        }
    }
    AppLabel {
        objectName: "leavingForceNote"
        visible: forceButton.visible
        text: ExperimentWords.leaveForce(root.stuck)
        wrap: true
        color: Theme.textSecondary
        Layout.fillWidth: true
    }
    // After a forced way out.
    AppLabel {
        objectName: "leftRun"
        visible: root.left
        text: Messages.said(root.behind)
        wrap: true
        Layout.fillWidth: true
    }
    AppLabel {
        objectName: "leftWorkers"
        visible: root.left && (root.behindFacts.workers ?? []).length > 0
        text: ExperimentWords.leftWorkers((root.behindFacts.workers ?? []).length)
        wrap: true
        color: Theme.textSecondary
        Layout.fillWidth: true
    }
    AppLabel {
        objectName: "leftInstruments"
        visible: root.left && (root.behindFacts.instruments ?? []).length > 0
        text: ExperimentWords.leftInstruments(root.behindFacts.instruments ?? [])
        wrap: true
        color: Theme.textSecondary
        Layout.fillWidth: true
    }
    Repeater {
        model: root.left ? (root.behindFacts.notSafe ?? []) : []
        AppLabel {
            required property string modelData
            objectName: "leftNotSafe"
            text: modelData
            wrap: true
            color: Theme.danger
            Layout.fillWidth: true
        }
    }

    buttons: [
        AppButton {
            id: stayButton
            objectName: "leavingStay"
            visible: root.asking
            text: root.refresh ? qsTr("Cancel") : qsTr("Stay")
            onClicked: root.stay()
        },
        AppButton {
            objectName: "leavingConfirm"
            visible: root.asking
            text: ExperimentWords.leaveConfirm(root.running, root.changing !== "" || root.unsavedNotes.length > 0, root.refresh)
            variant: "accent"
            onClicked: Run.leaveConfirm()
        },
        AppButton {
            id: forceButton
            objectName: "leavingForce"
            visible: (root.stopping && Run.leaveCanForce) || root.stuck
            text: qsTr("Leave anyway")
            variant: "danger"
            onClicked: Run.leaveAnyway()
        },
        AppButton {
            id: closeButton
            objectName: "leavingClose"
            visible: root.left
            text: qsTr("Close")
            onClicked: root.close()
        }
    ]
}
