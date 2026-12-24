import QtQuick
import QtQuick.Layouts
import NanoApp.Theme

// A centred picture, title and text, with room for one button (declare it inside).
Item {
    id: root

    property string iconName
    property string title
    property string text
    default property alias action: actionSlot.data

    implicitWidth: column.implicitWidth
    implicitHeight: column.implicitHeight
    Accessible.role: Accessible.Grouping
    Accessible.name: title

    data: [
        ColumnLayout {
            id: column

            anchors.centerIn: parent
            // As wide as its text, or as its buttons where they need more.
            width: Math.min(root.width, Math.max(Theme.space7 * Theme.space2, actionSlot.implicitWidth))
            spacing: Theme.space3

            Icon {
                visible: root.iconName !== ""
                name: root.iconName
                color: Theme.textMuted
                size: Theme.icon * 2
                Layout.alignment: Qt.AlignHCenter
            }
            AppLabel {
                visible: root.title !== ""
                text: root.title
                role: "number"
                wrap: true
                horizontalAlignment: Text.AlignHCenter
                Layout.fillWidth: true
                Layout.minimumWidth: 0
            }
            AppLabel {
                visible: root.text !== ""
                text: root.text
                role: "muted"
                wrap: true
                horizontalAlignment: Text.AlignHCenter
                Layout.fillWidth: true
                Layout.minimumWidth: 0
            }
            RowLayout {
                id: actionSlot

                Layout.alignment: Qt.AlignHCenter
                Layout.fillWidth: true
                Layout.maximumWidth: Math.min(implicitWidth, column.width)
                Layout.minimumWidth: 0
            }
        }
    ]
}
