import QtQuick
import QtQuick.Layouts
import NanoApp.Bridge
import NanoApp.Theme

// The card of a page: a frame, a heading with `actions` at its end, and what is declared inside
// below. It is as high as its content and fills the width it is given.
Rectangle {
    id: root

    property string title
    // The title names quantities (`V_ds`): drawn with their subscripts.
    property bool quantities: false
    // Space between the heading and the content, and between content items.
    property int spacing: Theme.space2
    // Room between the frame and the content.
    property real padding: Theme.space4
    // True: the content column is as high as the card (a child with `Layout.fillHeight` grows).
    property bool stretched: false
    // False: the card draws its own heading, `title` only names it.
    property bool headed: title !== "" || actionRow.children.length > 0
    property alias headingName: heading.objectName
    // What stands at the end of the heading.
    property alias actions: actionRow.data
    default property alias content: column.data

    implicitHeight: column.implicitHeight + padding * 2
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
        x: root.padding
        y: root.padding
        width: parent.width - root.padding * 2
        height: root.stretched ? parent.height - root.padding * 2 : implicitHeight
        spacing: root.spacing

        RowLayout {
            visible: root.headed
            spacing: Theme.space2
            Layout.fillWidth: true
            Layout.minimumWidth: 0

            AppLabel {
                id: heading
                readonly property bool drawn: root.quantities && Format.plain(root.title) !== root.title
                text: drawn ? Format.rich(root.title) : root.quantities ? Format.plain(root.title) : root.title
                textFormat: drawn ? Text.RichText : Text.PlainText
                clip: drawn && implicitWidth > width  // cut only when too wide: a subscript's tail stays
                Accessible.name: root.quantities ? Format.plain(root.title) : root.title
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
