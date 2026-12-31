pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Layouts
import NanoApp.Theme
import NanoApp.Controls
import NanoApp.Bridge

// A slim bar at the top of every screen but the run's own page, while a run goes or a queue is on: what runs,
// how far, "Show" (the run's page) and "Stop" (`Run.stop()`, as on the page). The window decides when it shows.
Rectangle {
    id: root
    objectName: "runBar"

    // The experiment's name, and the user's name for the run when there is one.
    readonly property string experimentName: Run.runExperiment !== "" ? Run.runExperiment : (Run.experiment.name ?? "")
    readonly property string runTitle: Run.view.name !== "" ? qsTr("%1 · %2").arg(Run.view.name).arg(experimentName) : experimentName
    // First and last stop of the bar in the Tab order.
    readonly property Item firstItem: showButton
    readonly property alias titleLabel: titleLabel
    readonly property alias progressBar: progressBar
    readonly property alias showButton: showButton
    readonly property alias stopButton: stopButton
    readonly property Item lastItem: stopButton

    // Show was asked: the window opens the run's page.
    signal showRun
    // Where Tab goes from Stop, and Shift+Tab from Show (the side bar's first and last stops).
    property Item after
    property Item before

    implicitHeight: Theme.controlHeightSmall + Theme.space3
    color: Theme.accentSoft
    Accessible.role: Accessible.ToolBar
    Accessible.name: qsTr("Run going")

    // The bar's empty stretches are part of the title bar (under the controls).
    AppDragArea {
        anchors.fill: parent
    }
    Rectangle {
        anchors.bottom: parent.bottom
        width: parent.width
        height: Theme.borderWidth
        color: Theme.accentRing
    }

    RowLayout {
        anchors.fill: parent
        anchors.leftMargin: Theme.space4 + Theme.titleInsetLeft
        anchors.rightMargin: Theme.space4 + Theme.titleInsetRight
        spacing: Theme.space4

        AppLabel {
            id: titleLabel
            objectName: "runBarTitle"
            text: {
                const running = Run.view.busy ? (Run.view.state === "paused" ? qsTr("Paused %1") : qsTr("Running %1")).arg(root.runTitle)
            : Messages.has(Queue.settling) ? Messages.said(Queue.settling) : ""
                return Queue.on && Queue.position > 0 ? ExperimentWords.queueStatus(Queue.position, Queue.total, running) : running
            }
            role: "strong"
            elide: Text.ElideRight
            Layout.fillWidth: true
            Layout.alignment: Qt.AlignVCenter
        }
        AppLabel {
            id: progressBar
            objectName: "runBarProgress"
            visible: Run.view.busy
            text: {
                if (Run.view.state !== "running")
                    return RunWords.statusText(Run.view.state, Run.view.elapsed)
                const points = RunWords.progressText(Run.view)
                return qsTr("%1 · %2").arg(points).arg(Format.duration(Run.view.elapsed))
            }
            role: "detail"
            color: Theme.textSecondary
            Layout.minimumWidth: implicitWidth
            Layout.alignment: Qt.AlignVCenter
        }
        AppButton {
            id: showButton
            objectName: "runBarShow"
            text: qsTr("Show")
            small: true
            Layout.minimumWidth: implicitWidth
            // handlers, not `KeyNavigation`: Qt ties the other item's own link back to the bar for good, and
            // the focus stuck there while the bar is hidden
            Keys.onBacktabPressed: root.before.forceActiveFocus(Qt.BacktabFocusReason)
            onClicked: root.showRun()
        }
        AppButton {
            id: stopButton
            objectName: "runBarStop"
            text: qsTr("Stop")
            variant: "danger"
            small: true
            keys: [KeyLabels.ctrlPeriod]
            spaceClicks: false
            Layout.minimumWidth: implicitWidth
            Keys.onTabPressed: root.after.forceActiveFocus(Qt.TabFocusReason)
            // as on the run's page: Space pauses or resumes, never stops
            Keys.onSpacePressed: event => {
                if (event.isAutoRepeat)
                    return
                if (Run.view.state === "paused")
                    Run.resume()
                else if (Run.view.state === "running")
                    Run.pause()
            }
            onClicked: Run.stop()
        }
    }
}
