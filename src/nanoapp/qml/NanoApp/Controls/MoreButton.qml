pragma ComponentBehavior: Bound
import QtQuick
import NanoApp.Theme

// The "more" button of a row or card: three dots, drawn here (there is no icon for it). Not a Tab stop:
// the row is, and opens its menu with the Menu key.
AppIconButton {
    id: root

    focusPolicy: Qt.NoFocus
    implicitHeight: Theme.controlHeightSmall

    Row {
        anchors.centerIn: parent
        spacing: Theme.dotSize

        Repeater {
            model: 3

            Rectangle {
                width: Theme.dotSize
                height: Theme.dotSize
                radius: Theme.radiusFull
                color: root.hovered ? Theme.text : Theme.textMuted
            }
        }
    }
}
