import QtQuick
import QtQuick.Layouts
import NanoApp.Theme

// The small capitals label of a side-bar section, with an optional button at its right
// (`actionLabel` is its accessible name and tooltip; `actionIcon` its icon).
RowLayout {
    id: root

    property string text
    property string actionLabel
    property string actionIcon
    property bool actionEnabled: true
    property string actionReason
    signal actionClicked

    spacing: Theme.space2
    implicitHeight: Theme.controlHeightSmall
    Layout.fillWidth: true
    Accessible.role: Accessible.StaticText
    Accessible.name: text

    AppLabel {
        text: root.text
        role: "caps"
        Layout.fillWidth: true
        Layout.leftMargin: Theme.space2
        Layout.alignment: Qt.AlignVCenter
    }
    AppIconButton {
        visible: root.actionLabel !== ""
        label: root.actionLabel
        iconName: root.actionIcon !== "" ? root.actionIcon : "plus"
        implicitHeight: Theme.controlHeightSmall
        enabled: root.actionEnabled
        disabledReason: root.actionReason
        Layout.alignment: Qt.AlignVCenter
        onClicked: root.actionClicked()
    }
}
