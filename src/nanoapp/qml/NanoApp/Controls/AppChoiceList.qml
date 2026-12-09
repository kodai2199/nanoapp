pragma ComponentBehavior: Bound

import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import NanoApp.Theme

// A list one chooses from with the keyboard, as one Tab stop: Up and Down move, Home and End jump,
// Enter (or a double click) activates. `items` is a list of `{text, icon}`; `current` is the
// chosen row. Rows are only drawn, the list itself holds focus.
Control {
    id: root

    property var items: []
    property int current: 0
    property real rowHeight: Theme.controlHeightLarge
    // Rows shown before the list scrolls.
    property int maxRows: 6
    // objectNames of a row and of its text.
    property string rowName
    property string textName
    readonly property alias list: view

    // The chosen row changed, by a key or a click.
    signal chosen(int index)
    // Enter or a double click on the chosen row.
    signal activated(int index)
    // A row was clicked with the mouse (after `chosen`).
    signal clicked(int index)

    function choose(index: int): void {
        const next = Math.max(0, Math.min(items.length - 1, index))
        if (next === current)
            return
        current = next
        chosen(next)
    }

    focusPolicy: Qt.StrongFocus
    padding: 0
    implicitHeight: Math.min(view.contentHeight, rowHeight * maxRows)
    implicitWidth: Theme.space7 * Theme.space2
    Accessible.role: Accessible.List

    onCurrentChanged: view.positionViewAtIndex(current, ListView.Contain)

    Keys.onPressed: event => {
        event.accepted = true
        switch (event.key) {
        case Qt.Key_Up:
            root.choose(root.current - 1)
            break
        case Qt.Key_Down:
            root.choose(root.current + 1)
            break
        case Qt.Key_Home:
            root.choose(0)
            break
        case Qt.Key_End:
            root.choose(root.items.length - 1)
            break
        case Qt.Key_Return:
        case Qt.Key_Enter:
            if (root.items.length > 0)
                root.activated(root.current)
            else
                event.accepted = false
            break
        default:
            event.accepted = false
        }
    }

    ListView {
        id: view
        anchors.fill: parent
        clip: true
        model: root.items
        boundsBehavior: Flickable.StopAtBounds
        currentIndex: root.current
        ScrollBar.vertical: AppScrollBar {}

        delegate: Item {
            id: row

            required property int index
            required property var modelData
            readonly property bool picked: root.current === index
            readonly property string glyph: modelData.icon ?? ""

            objectName: root.rowName
            width: view.width
            height: root.rowHeight
            Accessible.role: Accessible.ListItem
            Accessible.name: label.text
            Accessible.selected: picked

            Rectangle {
                anchors.fill: parent
                radius: Theme.radiusMedium
                color: row.picked ? Theme.surfaceSelected : area.containsMouse ? Theme.surfaceHover : Theme.clear
                border.width: row.picked && root.visualFocus ? Theme.focusWidth : 0
                border.color: Theme.accent
            }

            RowLayout {
                anchors.fill: parent
                anchors.leftMargin: Theme.space3
                anchors.rightMargin: Theme.space3
                spacing: Theme.space2

                Icon {
                    visible: row.glyph !== ""
                    name: row.glyph
                    size: Theme.iconSmall
                    color: row.picked ? Theme.accent : Theme.textMuted
                    Layout.alignment: Qt.AlignVCenter
                }

                AppLabel {
                    id: label
                    objectName: root.textName
                    text: row.modelData.text ?? ""
                    font.weight: row.picked ? Theme.weightBold : Theme.weightRegular
                    elide: Text.ElideRight
                    Layout.fillWidth: true
                    Layout.alignment: Qt.AlignVCenter
                }
            }

            MouseArea {
                id: area
                anchors.fill: parent
                hoverEnabled: true
                onPressed: root.forceActiveFocus(Qt.MouseFocusReason)
                onClicked: {
                    root.choose(row.index)
                    root.clicked(row.index)
                }
                onDoubleClicked: root.activated(row.index)
            }
        }
    }
}
