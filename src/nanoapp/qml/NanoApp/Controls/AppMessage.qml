import QtQuick
import QtQuick.Layouts
import NanoApp.Theme

// An inline message. tone: "info", "success", "warning" or "error".
Rectangle {
    id: root

    property string tone: "info"
    property string text
    // A second, muted line: the reason as the system gave it.
    property string detail
    // The accessible name of the close button; the button shows when this is not empty.
    property string closeLabel
    // A button after the text when this is not empty; `action` is its click.
    property string actionLabel
    property alias actionButton: actionItem
    readonly property alias closeButton: closeItem
    signal action
    signal closed

    readonly property color toneColor: tone === "success" ? Theme.success
        : tone === "warning" ? Theme.warning
        : tone === "error" ? Theme.danger : Theme.accentText

    implicitWidth: row.implicitWidth + Theme.space3 * 2
    implicitHeight: row.implicitHeight + Theme.space3 * 2
    radius: Theme.radiusMedium
    color: tone === "success" ? Theme.successSurface
        : tone === "warning" ? Theme.warningSurface
        : tone === "error" ? Theme.dangerSurface : Theme.surfaceSelected
    border.width: Theme.borderWidth
    border.color: toneColor
    Accessible.role: Accessible.AlertMessage
    Accessible.name: text

    // Height of the first line of text, or of the close button when that is taller: the icon, the text
    // and the button are centred on it.
    readonly property real lineBox: Math.max(message.implicitHeight / Math.max(1, message.lineCount),
                                             Theme.icon,
                                             closeLabel !== "" || actionLabel !== "" ? Theme.controlHeightSmall : 0)

    RowLayout {
        id: row

        anchors.fill: parent
        anchors.margins: Theme.space3
        spacing: Theme.space3

        Icon {
            name: root.tone === "success" ? "circle-check"
                : root.tone === "warning" ? "triangle-alert"
                : root.tone === "error" ? "circle-alert" : "info"
            color: root.toneColor
            Layout.alignment: Qt.AlignTop
            Layout.topMargin: (root.lineBox - size) / 2
        }
        ColumnLayout {
            spacing: Theme.space1
            Layout.fillWidth: true
            Layout.minimumWidth: 0
            Layout.alignment: Qt.AlignTop
            Layout.topMargin: (root.lineBox - message.implicitHeight / Math.max(1, message.lineCount)) / 2

            AppLabel {
                id: message
                text: root.text
                wrap: true
                Layout.fillWidth: true
                Layout.minimumWidth: 0
            }
            AppLabel {
                objectName: "messageDetail"
                visible: root.detail !== ""
                text: root.detail
                role: "detail"
                color: Theme.textMuted
                wrap: true
                Layout.fillWidth: true
                Layout.minimumWidth: 0
            }
        }
        AppButton {
            id: actionItem

            visible: root.actionLabel !== ""
            text: root.actionLabel
            implicitHeight: Theme.controlHeightSmall
            Layout.minimumWidth: implicitWidth
            Layout.alignment: Qt.AlignTop
            Layout.topMargin: (root.lineBox - Theme.controlHeightSmall) / 2
            onClicked: root.action()
        }

        AppIconButton {
            id: closeItem
        objectName: "messageClose"
            visible: root.closeLabel !== ""
            label: root.closeLabel
            iconName: "x"
            implicitHeight: Theme.controlHeightSmall
            Layout.alignment: Qt.AlignTop
            Layout.topMargin: (root.lineBox - Theme.controlHeightSmall) / 2
            onClicked: root.closed()
        }
    }
}
