pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Layouts
import NanoApp.Theme

// The bottom line: the keys that work now (`hints`, a list of `{keys, label}`) at the left, a state and
// a slot at the right.
Rectangle {
    id: root

    property var hints: []
    property string stateText
    default property alias trailing: slot.data

    implicitHeight: Theme.statusLineHeight
    implicitWidth: Theme.windowMinWidth
    color: Theme.surfaceSide
    Accessible.role: Accessible.StatusBar
    Accessible.name: stateText

    Rectangle {
        width: parent.width
        height: Theme.borderWidth
        color: Theme.divider
    }

    RowLayout {
        anchors.fill: parent
        anchors.leftMargin: Theme.space4 + Theme.space1
        anchors.rightMargin: Theme.space4 + Theme.space1
        spacing: Theme.space4 + Theme.space1

        RowLayout {
            spacing: Theme.space4 + Theme.space1
            Layout.fillWidth: true
            Layout.minimumWidth: 0

            Repeater {
                model: root.hints

                RowLayout {
                    required property var modelData

                    spacing: Theme.space2 - Theme.space1 / 2
                    Layout.fillWidth: true
                    Layout.maximumWidth: Math.ceil(implicitWidth)
                    Layout.minimumWidth: 0

                    AppKeys {
                        keys: parent.modelData.keys
                        small: true
                        Layout.alignment: Qt.AlignVCenter
                    }
                    AppLabel {
                        text: parent.modelData.label
                        role: "detail"
                        Layout.fillWidth: true
                    }
                }
            }
        }
        AppLabel {
            visible: root.stateText !== ""
            text: root.stateText
            role: "detail"
            color: Theme.textSecondary
            horizontalAlignment: Text.AlignRight
            Layout.fillWidth: false
            Layout.alignment: Qt.AlignRight | Qt.AlignVCenter
            Layout.maximumWidth: root.width * 0.4
        }
        RowLayout {
            id: slot
        // An empty slot takes no spacing.
        visible: slot.visibleChildren.length > 0

            spacing: Theme.space2
            Layout.fillWidth: false
        }
    }
}
