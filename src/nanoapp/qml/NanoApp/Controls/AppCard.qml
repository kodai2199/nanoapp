import QtQuick
import QtQuick.Layouts
import NanoApp.Theme

// A raised surface; what is declared inside it is laid out in a column. The border is drawn above the
// content, so a list that reaches the edge never covers it.
Rectangle {
    id: root

    property int padding: Theme.space4
    property alias spacing: column.spacing
    default property alias content: column.data

    implicitWidth: column.implicitWidth + padding * 2
    implicitHeight: column.implicitHeight + padding * 2
    radius: Theme.radiusLargeFrame
    color: Theme.surfaceCard

    data: [
        ColumnLayout {
            id: column

            anchors.fill: parent
            anchors.margins: root.padding
            spacing: Theme.space3
        },
        Rectangle {
            anchors.fill: parent
            radius: root.radius
            color: Theme.clear
            border.width: Theme.borderWidth
            border.color: Theme.divider
            z: 1
        }
    ]
}
