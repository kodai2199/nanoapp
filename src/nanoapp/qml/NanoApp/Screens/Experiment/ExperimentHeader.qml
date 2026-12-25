pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Layouts
import NanoApp.Theme
import NanoApp.Controls
import NanoApp.Bridge
import NanoApp.Screens

// The head of the experiment's page: crumbs, title, the state tag, and at its end Start again and Open in Runs
// (or Add to the runs queue), Pause and Stop, the hold line and the line that says why Start is off. Reads `Run` and `Queue`;
// what the person did goes out as signals, the page decides.
AppContentHeader {
    id: root
    // what the page knows: whose run is shown, whether it goes, what keeps Start off
    required property ExperimentState info
    required property var experiment
    required property bool showGoing
    required property var pausedRoles
    required property string projectName
    // the page's width: the action column takes at most half of it
    required property real pageWidth
    // crumb "Experiments": way back, first in Tab order.
    readonly property Item backButton: root.linkItem
    readonly property alias startButton: startButton
    readonly property alias openInRunsButton: openInRunsButton
    readonly property alias stopButton: stopButton
    readonly property alias goingRow: goingRow
    readonly property alias stateTag: stateTag
    readonly property alias startWaitLine: startWaitLine
    readonly property alias queueNextButton: queueNextButton
    readonly property alias holdRow: holdRow
    readonly property alias holdsAfterLine: holdsAfterLine
    readonly property alias holdAfterButton: holdAfterButton
    readonly property alias undoHoldButton: undoHoldButton
    readonly property alias pauseButton: pauseButton
    readonly property alias stopHint: stopHint
    readonly property alias pausedLine: pausedLine
    readonly property alias startLineRow: startLineRow
    readonly property alias startLine: startLine
    readonly property alias startAction: lineAction
    signal backRequested
    signal startRequested
    signal openInRunsRequested
    signal startReadyRequested
    signal pauseRequested
    signal actionRequested(string action)

    crumbs: [qsTr("Experiments"), root.experiment.name ?? ""]
    linkedCrumb: 0
    linkName: "backButton" // lint-ok: an item's name, not shown
    onCrumbClicked: root.backRequested()
    title: root.experiment.name ?? ""
    subtitle: (root.experiment.description ?? "") !== "" ? root.experiment.description
        : root.info.mine && Run.view.name !== "" ? qsTr("Run %1 · %2 · %3").arg(Run.view.name).arg(Shell.userName).arg(root.projectName)
        : qsTr("%1 · %2").arg(Shell.userName).arg(root.projectName)
    beside: AppTag {
        id: stateTag
        objectName: "stateTag"
        visible: root.info.stateText !== ""
        text: root.info.stateText
        tone: root.info.going ? RunWords.goingTone(Run.view.state) : root.info.ended ? (root.info.notSafe ? "danger" : RunWords.outcomeTone(root.info.outcome)) : "accent"
    }

    ColumnLayout {
        spacing: Theme.space2
        Layout.alignment: Qt.AlignTop
        Layout.maximumWidth: Math.round(root.pageWidth / 2)

        RowLayout {
            spacing: Theme.space2
            visible: root.info.afterRun && !root.info.elsewhere
            Layout.alignment: Qt.AlignRight
            Layout.minimumWidth: implicitWidth

            AppButton {
                id: openInRunsButton
                objectName: "openInRunsButton"
                visible: root.info.kept
                text: qsTr("Open in Runs")
                iconName: "list"
                Layout.minimumWidth: implicitWidth
                onClicked: root.openInRunsRequested()
            }
            Timer {
                id: justStarted
                // some set it to seconds: a Stop meant as one must not wait for that
                interval: Math.min(Application.styleHints.mouseDoubleClickInterval, 500)
            }
            AppButton {
                id: startButton
                objectName: "startButton"
                visible: root.info.afterRun && !root.showGoing && !root.info.elsewhere && !Queue.on
                text: qsTr("Start again")
                variant: "accent"
                large: true
                enabled: Run.canStart && !root.info.needsConfirm
                keys: [KeyLabels.ctrlEnter]
                Layout.minimumWidth: implicitWidth
                onEnabledChanged: root.startReadyRequested()
                onVisibleChanged: root.startReadyRequested()
                onClicked: {
                    justStarted.restart()
                    root.startRequested()
                }
            }
        }
        // Another experiment runs: Start waits for its end, and this is the way on.
        AppLabel {
            id: startWaitLine
            objectName: "startWaitLine"
            visible: root.info.elsewhere && root.info.queueable
            text: root.info.queuedHere ? qsTr("Queued: starts when %1 ends").arg(Run.runExperiment)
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
            visible: root.info.elsewhere
            enabled: root.info.queueable && !root.info.needsConfirm
            text: qsTr("Add to runs queue")
            variant: "accent"
            large: true
            keys: [KeyLabels.ctrlEnter]
            Layout.alignment: Qt.AlignRight
            Layout.minimumWidth: implicitWidth
            onClicked: root.startRequested()
        }
        ColumnLayout {
            spacing: Theme.space2
            id: goingRow
            visible: root.showGoing
            Layout.alignment: Qt.AlignRight
            Layout.minimumWidth: implicitWidth // the buttons stay whole

            RowLayout {
                id: holdRow
                objectName: "holdRow"
                visible: root.info.holdAfterShown || root.info.holdsAfterShown
                spacing: Theme.space2
                Layout.alignment: Qt.AlignRight
                Layout.minimumWidth: implicitWidth
                
                AppLabel {
                    id: holdsAfterLine
                    objectName: "holdsAfterLine"
                    visible: root.info.holdsAfterShown
                    text: Queue.position > 0 ? qsTr("Holds after run %1 of %2").arg(Queue.position).arg(Queue.total) : qsTr("Holds after this run")
                    color: Theme.warning
                    font.features: Theme.tabularDigits
                    Layout.alignment: Qt.AlignVCenter
                }
                AppButton {
                    id: holdAfterButton
                    objectName: "holdAfterButton"
                    visible: root.info.holdAfterShown
                    text: qsTr("Hold after this run")
                    keys: [KeyLabels.ctrlH]
                    Layout.minimumWidth: implicitWidth
                    onClicked: Queue.setHoldAfter(true)
                }
                AppButton {
                    id: undoHoldButton
                    objectName: "undoHoldButton"
                    visible: root.info.holdsAfterShown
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
                    text: Run.view.state === "paused" ? qsTr("Resume") : qsTr("Pause")
                    // stays on until Run says it is over (`going`), or the focus on it would fall
                    // before the page has read it
                    enabled: root.info.canPause || (root.showGoing && Run.view.outcome !== "")
                    keys: [KeyLabels.space]
                    Layout.minimumWidth: implicitWidth
                    onClicked: root.pauseRequested()
                }
                AppButton {
                    id: stopButton
                    objectName: "stopButton"
                    text: qsTr("Stop")
                    variant: "danger"
                    large: true
                    keys: [KeyLabels.ctrlPeriod]
                    Layout.minimumWidth: implicitWidth
                    // Stop takes the place of Start again: the second press of a double click is not a Stop
                    onClicked: if (!justStarted.running) Run.stop()
                }
            }
        }
        AppLabel {
            id: stopHint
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
            id: pausedLine
            objectName: "pausedLine"
            visible: root.info.runState === "paused" && root.pausedRoles.length > 0
            text: RunWords.pausedText(root.pausedRoles)
            color: Theme.warning
            font.features: Theme.tabularDigits
            wrap: true
            Layout.fillWidth: true
            Layout.preferredWidth: 0 // wraps at the buttons' width, never widens the header
            Layout.minimumWidth: 0
        }
        RowLayout {
            id: startLineRow
            objectName: "startLineRow"
            visible: root.info.lineShown
            spacing: Theme.space2
            Layout.alignment: Qt.AlignRight
            Layout.maximumWidth: Theme.cardMinWidth

            AppLabel {
                id: startLine
                objectName: "startLine"
                text: root.info.line.text
                color: root.info.line.tone === "busy" ? Theme.textMuted : Theme.danger
                horizontalAlignment: Text.AlignRight
                wrap: true
                Layout.fillWidth: true
                Layout.minimumWidth: 0
            }
            AppButton {
                id: lineAction
                objectName: "startAction"
                visible: root.info.line.action !== ""
                text: ExperimentWords.actionText(root.info.line.action)
                variant: "quiet"
                small: true
                Layout.alignment: Qt.AlignTop
                Layout.minimumWidth: implicitWidth
                onClicked: root.actionRequested(root.info.line.action)
            }
        }
    }
}
