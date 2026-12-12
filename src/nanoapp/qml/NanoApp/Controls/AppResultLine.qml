import QtQuick
import QtQuick.Layouts
import NanoApp.Theme

// The line that says how a run ended: an icon, the verdict (`text`, bold) and what goes with it (`detail`,
// muted), and the actions the caller declares inside (buttons), on the right or, with `actionsBelow`,
// on a row of their own. tone: "done", "stopped", "failed" or "notsafe" (the last two are in danger colours).
GridLayout {
    id: root

    property string tone: "done"
    property string text
    property string detail
    property bool actionsBelow: false
    default property alias actions: slot.data
    readonly property alias verdictLabel: verdict
    readonly property alias detailLabel: detailText
    readonly property color toneColor: tone === "done" ? Theme.success
        : tone === "stopped" ? Theme.warning : Theme.danger
    readonly property string iconName: tone === "done" ? "check"
        : tone === "stopped" ? "triangle-alert" : "circle-alert"

    columns: 3
    columnSpacing: Theme.space3
    rowSpacing: slot.height > 0 ? Theme.space3 : 0
    implicitWidth: Theme.cardMinWidth

    Accessible.role: tone === "failed" || tone === "notsafe" ? Accessible.AlertMessage : Accessible.StaticText
    Accessible.name: detail !== "" ? text + ", " + detail : text

    Icon {
        objectName: "icon"
        name: root.iconName
        color: root.toneColor
        Layout.row: 0
        Layout.column: 0
        Layout.alignment: Qt.AlignVCenter
    }
    // The verdict and what goes with it: on one line when they fit, the detail on the next when they do not.
    Flow {
        id: words

        spacing: Theme.space2
        Layout.row: 0
        Layout.column: 1
        Layout.fillWidth: true
        Layout.minimumWidth: 0
        Layout.preferredHeight: childrenRect.height
        Layout.alignment: Qt.AlignVCenter

        AppLabel {
            id: verdict
            objectName: "verdict"
            text: root.text
            role: "name"
            wrap: true // a long verdict wraps; the full text is in the details too
            width: Math.min(Math.ceil(implicitWidth), words.width)
        }
        // the detail as it reads beside the verdict, measured to know whether it fits there
        AppLabel {
            id: probe

            visible: false
            text: "· " + root.detail
        }
        AppLabel {
            id: detailText
            objectName: "detail"
            visible: root.detail !== ""
            // a detail that wraps onto a row of its own starts there without the separator
            text: Math.ceil(verdict.width) + words.spacing + Math.ceil(probe.implicitWidth) <= words.width ? probe.text : root.detail
            color: Theme.textSecondary
            wrap: true // a long detail wraps: the kept and zeroed part is never cut
            width: Math.min(Math.ceil(implicitWidth), words.width)
        }
    }
    Flow {
        id: slot

        objectName: "actions"
        // by what is declared, not by what shows: a Flow hidden for having no visible child never shows again
        visible: children.length > 0
        spacing: Theme.space2
        Layout.row: root.actionsBelow ? 1 : 0
        Layout.column: root.actionsBelow ? 1 : 2
        Layout.alignment: root.actionsBelow ? Qt.AlignLeft | Qt.AlignTop : Qt.AlignRight | Qt.AlignVCenter
        Layout.fillWidth: root.actionsBelow
        Layout.columnSpan: root.actionsBelow ? 2 : 1
    }
}
