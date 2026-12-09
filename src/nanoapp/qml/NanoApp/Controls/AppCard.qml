import QtQuick
import QtQuick.Layouts
import NanoApp.Theme

// The card of a page: a frame, a heading with `actions` at its end, and what is declared inside
// below. It is as high as its content and fills the width it is given.
Rectangle {
    id: root

    property string title
    // Space between the heading and the content, and between content items.
    property int spacing: Theme.space2
    // False: the card draws its own heading, `title` only names it.
    property bool headed: title !== "" || actionRow.children.length > 0
    property alias headingName: heading.objectName
    // What stands at the end of the heading.
    property alias actions: actionRow.data
    default property alias content: column.data

    implicitHeight: column.implicitHeight + Theme.space4 * 2
    implicitWidth: Theme.cardMinWidth
    radius: Theme.radiusLarge
    color: Theme.surfaceCard
    border.width: Theme.borderWidth
    border.color: Theme.divider
    Layout.fillWidth: true
    Layout.minimumWidth: 0
    Layout.alignment: Qt.AlignTop
    Accessible.role: Accessible.Grouping
    Accessible.name: title

    ColumnLayout {
        id: column
        x: Theme.space4
        y: Theme.space4
        width: parent.width - Theme.space4 * 2
        spacing: root.spacing

        RowLayout {
            visible: root.headed
            spacing: Theme.space2
            Layout.fillWidth: true
            Layout.minimumWidth: 0

            AppLabel {
                id: heading
                text: root.title
                role: "name"
                elide: Text.ElideRight
                Layout.fillWidth: true
                Layout.minimumWidth: 0
            }

            RowLayout {
                id: actionRow
                spacing: Theme.space2
            }
        }
    }
}
