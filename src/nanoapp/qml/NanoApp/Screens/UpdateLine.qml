pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import NanoApp.Theme
import NanoApp.Controls
import NanoApp.Bridge

// What the updates have to say on the start screen (M7, R8, R9): the note of the last update, told once;
// the line "NanoApp 0.8.0 is out. You have 0.7.0." with Update, What is new and a ✕; and why an update did not go.
// Update asks the app's leaving question first (`Updates.askToLeave`): nothing starts until the person goes on.
ColumnLayout {
    id: root
    objectName: "updateLine"

    // A run goes, the queue is on or entries wait: an update would end them.
    readonly property bool working: Run.busy || Run.leaving !== "" || Queue.on || Queue.waiting > 0
    readonly property bool offered: Updates.available.version !== undefined
    readonly property bool hasOutcome: Updates.outcome.version !== undefined
    readonly property var refusal: Updates.message
    readonly property bool refused: root.refusal.code !== undefined
        && ["update", "askToLeave", "leave", "openPage", "showLog", "dismiss"].includes(root.refusal.action) // lint-ok: actions, not shown
    // For the tab order: where Tab goes from the ✕ (null: the next item on the screen), and the ends of the line.
    property Item after
    // ... and where Shift+Tab goes from the first item of the line (null: the previous item on the screen).
    property Item before
    readonly property Item firstItem: root.offered ? (Updates.how === "command" ? commandField : updateButton) : null
    readonly property Item lastItem: root.offered ? dismissButton : null

    spacing: Theme.space3
    visible: root.offered || root.hasOutcome || root.refused

    // The first line of what the failed update said (the log's tail), without its final full stop.
    function firstLine(text) {
        return String(text).split("\n")[0].trim().replace(/[.\s]+$/, "")
    }

    function outcomeText(outcome) {
        if (outcome.ok)
            return qsTr("Updated to %1.").arg(outcome.version)
        const reason = root.firstLine(outcome.reason) !== "" ? root.firstLine(outcome.reason) : qsTr("see the log")
        if (outcome.restored === true)
            return qsTr("The update to %1 failed: %2. %3 is still here.").arg(outcome.version).arg(reason).arg(Shell.version)
        if (outcome.restored === false)
            return qsTr("The update to %1 failed: %2, and %3 could not be put back: run the install line again.")
                .arg(outcome.version).arg(reason).arg(Shell.version)
        return qsTr("The update to %1 failed: %2.").arg(outcome.version).arg(reason)
    }

    function refusalText(code, detail) {
        switch (code) {
        case "busy":
            return qsTr("Not now: an update is being prepared, or a run or a queue is going. Try again when it is done.")
        case "no-update":
            return qsTr("There is no update to install.")
        case "not-self":
            return qsTr("This install is updated another way. Use the page or the command shown.")
        case "not-prepared":
            return qsTr("No update was ready to start. Press Update again.")
        case "no-previous":
            return qsTr("This version is not a release, so an update could not be undone. Nothing was changed.")
        case "no-constraints":
            return qsTr("The list of parts of the release could not be fetched. Nothing was changed; check the connection and try again.")
        case "not-writable":
        case "os-error":
            return qsTr("The choice could not be saved: %1. The line stays.").arg(detail)
        case "internal":
            return qsTr("Something went wrong: %1. Nothing was changed.").arg(detail)
        default:
            return Messages.text(code, detail)
        }
    }

    // Update asks the leaving question once the files are ready; the person's answer starts it or drops it.
    Connections {
        target: Updates
        function onReadyToLeave() {
            Updates.askToLeave()
        }
    }

    AppMessage {
        objectName: "updateOutcome"
        visible: root.hasOutcome
        tone: Updates.outcome.ok ? "success" : "warning"
        text: root.hasOutcome ? root.outcomeText(Updates.outcome) : ""
        closeLabel: qsTr("Close")
        actionLabel: Updates.outcome.ok ? "" : qsTr("Show the log")
        actionButton.objectName: "updateShowLog"
        onAction: Updates.showLog()
        onClosed: Updates.dismissOutcome()
        Layout.fillWidth: true
    }

    Rectangle {
        id: line
        objectName: "updateBanner"
        visible: root.offered
        implicitHeight: row.implicitHeight + Theme.space3 * 2
        radius: Theme.radiusMedium
        color: Theme.surfaceSelected
        border.width: Theme.borderWidth
        border.color: Theme.accentText
        Accessible.role: Accessible.AlertMessage
        Accessible.name: updateText.text
        Layout.fillWidth: true

        RowLayout {
            id: row

            anchors.fill: parent
            anchors.margins: Theme.space3
            spacing: Theme.space3

            Icon {
                name: "info"
                color: Theme.accentText
                Layout.alignment: Qt.AlignVCenter
            }
            AppLabel {
                id: updateText
                objectName: "updateText"
                text: root.offered ? qsTr("NanoApp %1 is out. You have %2.").arg(Updates.available.version).arg(Shell.version) : ""
                wrap: true
                Layout.fillWidth: true
                Layout.alignment: Qt.AlignVCenter
            }
            // An install that updates itself: Update. One that cannot: the page to download from, or the
            // command of its package manager to run.
            AppTextField {
                id: commandField
                objectName: "updateCommand"
                visible: Updates.how === "command"
                text: Updates.command
                readOnly: true
                Accessible.name: qsTr("The command that updates NanoApp")
                Layout.preferredWidth: Theme.space7 * 4
                Layout.alignment: Qt.AlignVCenter
                KeyNavigation.tab: newsButton
                KeyNavigation.backtab: root.before
            }
            AppButton {
                id: updateButton
                objectName: "updateButton"
                visible: Updates.how !== "command"
                text: Updates.how === "self" ? qsTr("Update") : qsTr("Download")
                variant: "accent"
                small: true
                busy: Updates.busy
                enabled: (Updates.how !== "self" || !root.working) && !Updates.busy
                Layout.alignment: Qt.AlignVCenter
                KeyNavigation.tab: newsButton
                KeyNavigation.backtab: root.before
                HoverHandler {
                    id: updateHover
                }
                AppToolTip {
                    objectName: "updateReason"
                    text: qsTr("Not while a run goes or entries wait: an update would end them.")
                    visible: updateHover.hovered && !updateButton.enabled
                }
                onClicked: Updates.how === "self" ? Updates.update() : Updates.openPage()
            }
            AppButton {
                id: newsButton
                objectName: "updateNews"
                text: qsTr("What is new")
                small: true
                Layout.alignment: Qt.AlignVCenter
                KeyNavigation.tab: dismissButton
                KeyNavigation.backtab: Updates.how === "command" ? commandField : updateButton
                onClicked: Updates.openPage()
            }
            AppIconButton {
                id: dismissButton
                objectName: "updateDismiss"
                label: qsTr("Hide until the next version")
                iconName: "x"
                implicitHeight: Theme.controlHeightSmall
                KeyNavigation.tab: root.after
                KeyNavigation.backtab: newsButton
                Layout.alignment: Qt.AlignVCenter
                onClicked: Updates.dismiss()
            }
        }
    }

    AppMessage {
        objectName: "updateMessage"
        visible: root.refused
        tone: "error"
        text: root.refused ? root.refusalText(root.refusal.code, root.refusal.detail) : ""
        Layout.fillWidth: true
    }
}
