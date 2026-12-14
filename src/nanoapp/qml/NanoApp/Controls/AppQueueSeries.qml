import QtQuick
import QtQuick.Layouts
import NanoApp.Theme

// The heading of a series in the queue, above its rows: "Series 1 · step 3 of 30, 80 K", and a ⋯ button
// whose menu removes the series (its rows still waiting). It only says what was asked (`removeRequested`);
// the queue is the caller's.
Item {
    id: root

    property string text
    readonly property alias menu: menu
    readonly property alias moreButton: more

    signal removeRequested

    implicitHeight: Theme.controlHeightSmall
    Layout.fillWidth: true
    Layout.minimumWidth: 0
    Accessible.role: Accessible.Heading
    Accessible.name: root.text

    AppLabel {
        text: root.text
        role: "strong"
        elide: Text.ElideRight
        anchors.left: parent.left
        anchors.leftMargin: Theme.space3
        anchors.right: more.left
        anchors.rightMargin: Theme.space2
        anchors.verticalCenter: parent.verticalCenter
    }
    MoreButton {
        id: more
        objectName: "moreButton"
        label: qsTr("More series")
        anchors.right: parent.right
        anchors.rightMargin: Theme.space2
        anchors.verticalCenter: parent.verticalCenter
        onClicked: menu.openAt(root, root.mapFromItem(more, Qt.point(0, more.height)))
    }
    AppMenu {
        id: menu
        items: [
            { id: "remove", text: qsTr("Remove"), danger: true, iconName: "trash-2" } // lint-ok: id of a menu entry, not shown
        ]
        onTriggered: itemId => root.removeRequested()
    }
}
