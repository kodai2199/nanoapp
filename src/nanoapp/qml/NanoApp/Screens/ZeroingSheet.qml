pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import NanoApp.Theme
import NanoApp.Controls
import NanoApp.Bridge

// Leaving the bench: while the outputs are brought to zero it cannot be dismissed; when a channel could not be
// made safe it turns red, says which and why, and offers the way on.
AppDialog {
    id: root
    objectName: "zeroingSheet"

    readonly property bool stuck: !Bench.active && !Bench.closing && !Bench.opening && Bench.notSafe.length > 0
    readonly property bool needed: Bench.closing || stuck
    // The channels the bench holds, with their last readings (kept while it closes).
    readonly property var bound: Bench.roles.filter(role => role.channel !== "")

    function shown(entry): string {
        return (entry.readings ?? []).filter(r => r.value !== "–").map(r => r.value + " " + r.unit).join(" · ")
    }

    title: stuck ? qsTr("Some outputs are not at zero") : qsTr("Bringing outputs to zero…")
    closePolicy: Popup.NoAutoClose
    initialFocus: stuck ? retry : null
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

    // A close that ends stuck puts the focus on "Try again" every time; once the group is left, nothing stays.
    Connections {
        target: Bench
        function onLeaveStuck() { if (root.visible) retry.forceActiveFocus() }
        function onLeft() { if (root.visible && !root.needed) root.close() }
    }

    AppLabel {
        visible: !root.stuck
        text: qsTr("NanoApp is bringing every channel to zero before it lets go of the instruments.")
        wrap: true
        color: Theme.textSecondary
        Layout.fillWidth: true
    }
    AppLabel {
        visible: root.stuck
        text: qsTr("NanoApp could not make these channels safe. Check the instruments before you go on.")
        wrap: true
        color: Theme.danger
        Layout.fillWidth: true
    }
    Repeater {
        model: root.stuck ? Bench.notSafe : root.bound

        RowLayout {
            id: row
            objectName: "zeroingRow"

            required property var modelData

            spacing: Theme.space3
            Layout.fillWidth: true

            AppStateDot {
                status: root.stuck ? "bad" : "busy"
                text: root.stuck ? BenchWords.notSafe(row.modelData) : row.modelData.name
                Layout.fillWidth: true
            }
            AppLabel {
                visible: !root.stuck
                text: root.shown(row.modelData)
                color: Theme.textMuted
                font.features: Theme.tabularDigits
            }
        }
    }

    buttons: [
        AppButton {
            objectName: "stayButton"
            visible: root.stuck
            text: qsTr("Stay")
            variant: "quiet"
            onClicked: Bench.cancelLeave()
        },
        AppButton {
            id: retry
            objectName: "tryAgainButton"
            visible: root.stuck
            text: qsTr("Try again")
            onClicked: Bench.leave()
        },
        AppButton {
            objectName: "leaveAnywayButton"
            visible: root.stuck
            text: qsTr("Leave anyway")
            variant: "danger"
            onClicked: Bench.leaveAnyway()
        }
    ]
}
