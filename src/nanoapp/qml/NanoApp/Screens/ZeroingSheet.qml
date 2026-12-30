pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import NanoApp.Theme
import NanoApp.Controls
import NanoApp.Bridge

// Leaving the instruments, in two phases: the outputs are brought to zero (the sheet cannot be dismissed), then the instruments
// is closed. When a channel could not be made safe the instruments are still open and connected: the sheet turns red,
// says which and why, and offers three ways on.
AppDialog {
    id: root
    objectName: "zeroingSheet"
    readonly property alias introLabel: introLabel
    readonly property alias stayButton: stayButton
    readonly property Item zeroingRows: rowRepeater
    readonly property alias zeroEstimate: zeroEstimate
    readonly property alias awaitedLabel: awaitedLabel
    readonly property alias waitingExplanation: waitingExplanation
    readonly property alias stuckExplanation: stuckExplanation
    readonly property alias retryButton: retry
    readonly property alias leaveButton: leave

    readonly property bool stuck: Instruments.stuck && !Instruments.closing
    // With no channel kept on there is nothing to bring to zero: no sheet to flash and block clicks.
    readonly property bool needed: Instruments.closing && (Instruments.zeroing || Instruments.notSafe.length > 0 || bound.length > 0) || stuck
    // The outputs are on their way to zero and the instruments wait for them: "Stay" is there from the
    // start, "Leave anyway" once `lateAfter` milliseconds have passed.
    readonly property bool waiting: Instruments.closing && Instruments.zeroing
    // The second phase: the instruments are being closed, and no button is left to press.
    readonly property bool lettingGo: Instruments.closing && Instruments.lettingGo
    property int lateAfter: 10000
    property bool late: false
    // The instruments the zero waits for, which are still connecting: "Leave anyway" is there at once.
    readonly property string awaited: Instruments.zeroWaiting.join(", ")
    // The channels of the connected instruments that are made safe: by what each is wired to, else by its place.
    readonly property var bound: Instruments.instruments.filter(item => item.state === "connected")
        .map(item => item.channelKinds.filter(channel => channel.kinds.length > 0)
            .map(channel => ({ label: channel.wiredTo !== "" ? channel.wiredTo : qsTr("%1 · %2").arg(item.name).arg(channel.name) })))
        .reduce((all, rows) => all.concat(rows), [])

    title: stuck ? qsTr("Some outputs are not at zero") : lettingGo ? qsTr("Closing the instruments…") : qsTr("Bringing outputs to zero…")
    closePolicy: Popup.NoAutoClose
    initialFocus: stuck ? retry : waiting ? stayButton : null
    width: parent ? Math.min(Theme.finderWidth, parent.width - Theme.space6 * 2) : Theme.finderWidth

    onNeededChanged: {
        // `visible`, not `opened`, for closing: a close that comes while the sheet is still fading in must not
        // be lost; and opening is asked again even while it fades out (stuck follows closing a moment later).
        if (needed) {
            if (!opened)
                open()
        } else if (visible) {
            close()
        }
    }
    Component.onCompleted: if (needed) open()
    onWaitingChanged: if (!waiting) late = false

    // Stay: back to the instruments, and an update that waited for the leave is forgotten.
    function stay() {
        Instruments.cancelLeave()
        Health.cancelUpdate()
    }

    // The sheet closed from outside while a leave still waits on it (not by the leave going through):
    // the same as Stay for the update.
    Connections {
        target: root
        function onAboutToHide() {
            if (root.needed)
                Health.cancelUpdate()
        }
    }

    Timer {
        interval: root.lateAfter
        running: root.waiting
        onTriggered: root.late = true
    }

    // A close that ends stuck puts the focus on "Try again" every time; once the project is left, nothing stays.
    Connections {
        target: Instruments
        function onLeaveStuck() { if (root.visible) retry.forceActiveFocus() }
        function onLeft() { if (root.visible && !root.needed) root.close() }
    }

    AppLabel {
        id: introLabel
        visible: !root.stuck
        text: root.lettingGo ? qsTr("NanoApp is letting go of the instruments.") : qsTr("NanoApp is bringing every channel to zero before it lets go of the instruments.")
        wrap: true
        color: Theme.textSecondary
        Layout.fillWidth: true
    }
    AppMessageLine {
        visible: root.stuck
        text: qsTr("NanoApp could not make these channels safe. Check the instruments.")
    }
    Repeater {
        id: rowRepeater
        model: root.stuck ? Instruments.notSafe : root.bound

        RowLayout {
            id: row

            required property var modelData

            spacing: Theme.space3
            Layout.fillWidth: true

            AppStateDot {
                status: root.stuck ? "bad" : "busy"
                text: root.stuck ? Messages.said(row.modelData.problem) : row.modelData.label
                Layout.fillWidth: true
            }
        }
    }

    AppLabel {
        id: zeroEstimate
        visible: root.waiting && Instruments.zeroRemaining > 0
        text: InstrumentsWords.estimate(Instruments.zeroRemaining)
        color: Theme.textMuted
        font.features: Theme.tabularDigits
        Layout.fillWidth: true
    }
    AppLabel {
        id: awaitedLabel
        visible: root.waiting && root.awaited !== ""
        text: Instruments.canLeaveAnyway ? qsTr("Waiting for %1 to connect, to bring its outputs to zero. “Leave anyway” does not wait: they stay as they are.").arg(root.awaited)
            : qsTr("Waiting for %1 to connect, to bring its outputs to zero.").arg(root.awaited)
        wrap: true
        Layout.fillWidth: true
    }
    AppLabel {
        id: waitingExplanation
        visible: root.waiting && !root.stuck && !Instruments.lettingGo
        text: root.late && Instruments.canLeaveAnyway ? qsTr("It is taking long. “Stay” goes back to the instruments, where the outputs keep going to zero; “Leave anyway” lets the instruments go: each makes one last attempt at zero.")
            : Instruments.canLeaveAnyway ? qsTr("“Stay” goes back to the instruments: the outputs keep going to zero there.")
            : qsTr("“Cancel” goes back to the instruments: the outputs keep going to zero there.")
        wrap: true
        color: Theme.textSecondary
        Layout.fillWidth: true
    }
    AppLabel {
        id: stuckExplanation
        visible: root.stuck
        text: Instruments.canLeaveAnyway ? qsTr("The instruments are still connected. “Try again” brings the outputs to zero once more, “Stay” goes back to the instruments, and “Leave anyway” lets the instruments go: each one makes its own last attempt at zero.")
            : qsTr("Nothing was reconnected. Connect the instrument again and bring its output to zero, then try again.")
        wrap: true
        color: Theme.textSecondary
        Layout.fillWidth: true
    }

    buttons: [
        AppButton {
            id: stayButton
            objectName: "stayButton"
            visible: root.stuck || (root.waiting && !Instruments.lettingGo)
            // a refresh that cannot go on is cancelled: there is nothing to stay in or leave
            text: Instruments.canLeaveAnyway ? qsTr("Stay") : qsTr("Cancel")
            variant: "quiet"
            onClicked: root.stay()
        },
        AppButton {
            id: retry
            visible: root.stuck
            text: qsTr("Try again")
            onClicked: Instruments.leave()  // asked again: the zero is really tried again
        },
        AppButton {
            id: leave
            visible: Instruments.canLeaveAnyway && (root.stuck || (root.waiting && !Instruments.lettingGo && (root.late || root.awaited !== "")))
            text: qsTr("Leave anyway")
            variant: "danger"
            onClicked: Instruments.leaveAnyway()
        }
    ]
}
