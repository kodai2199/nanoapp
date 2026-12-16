pragma ComponentBehavior: Bound
import QtQuick
import NanoApp.Bridge
import NanoApp.Theme

// The width of a page's column, and the two strips beside it that drag it. The page puts its column at
// `columnX` with `columnWidth` and declares this after the column, over it. The width is a share of the space
// right of the side bar (`available`): the user's own (`Settings.columnShare`), else a default by the height of
// the screen the window is on, never narrower than `Theme.columnMinWidth` nor, when there is room, closer to
// the edges than `Theme.space6`. A strip stands in the gutter just outside the column, so it takes no click
// from a card, and starts under the window buttons. Dragging resizes both sides at once and live; letting go
// keeps the share, a double click goes back to the default. A screen with no user yet (`resizable` false) has the default and no strips.
Item {
    id: root

    property real available: parent ? parent.width : 0
    // Only the default share depends on it; a test sets it.
    property real screenHeight: Screen.height
    property bool resizable: true

    readonly property alias leftEdge: leftEdge
    readonly property alias rightEdge: rightEdge

    readonly property real shareMin: 0.3
    readonly property real defaultShare: root.screenHeight >= 1440 ? 0.5 : root.screenHeight >= 1080 ? 0.66 : 1
    readonly property real kept: root.resizable ? Settings.columnShare : 0
    readonly property real share: root.dragging ? root.dragShare : root.kept > 0 ? root.kept : root.defaultShare
    readonly property real columnMin: Math.min(Theme.columnMinWidth, root.available)
    readonly property real columnMax: Math.max(root.columnMin, root.available - Theme.space6 * 2)
    readonly property real columnWidth: Math.round(Math.max(root.columnMin, Math.min(root.share * root.available, root.columnMax)))
    readonly property real columnX: (root.available - root.columnWidth) / 2

    // While a strip is dragged: the share the pointer asks for, within what the column can be.
    property bool dragging: false
    property real dragShare: 0

    anchors.fill: parent
    z: 1

    function dragTo(width) {
        const least = Math.max(root.shareMin, root.columnMin / root.available)
        const most = root.columnMax / root.available
        root.dragShare = Math.min(most, Math.max(least, width / root.available))
        root.dragging = true
    }

    function drop() {
        if (!root.dragging)
            return
        Settings.setColumnShare(root.dragShare >= root.columnMax / root.available ? 1 : root.dragShare)
        root.dragging = false
    }

    component Edge: MouseArea {
        id: edge

        // -1 on the left of the column, 1 on its right.
        required property int side
        property real startWidth: 0
        property real startPointer: 0

        function pointer(mouse) {
            return mapToItem(root, mouse.x, 0).x
        }

        visible: root.resizable && root.available > Theme.columnMinWidth
        x: edge.side < 0 ? root.columnX - width : root.columnX + root.columnWidth
        y: Theme.titleBarHeight
        width: Math.max(0, Math.min(Theme.columnEdgeWidth, root.columnX))
        height: root.height - Theme.titleBarHeight
        acceptedButtons: Qt.LeftButton
        hoverEnabled: true
        cursorShape: Qt.SizeHorCursor
        onPressed: mouse => {
            edge.startWidth = root.columnWidth
            edge.startPointer = edge.pointer(mouse)
        }
        onPositionChanged: mouse => {
            if (edge.pressed)
                root.dragTo(edge.startWidth + 2 * edge.side * (edge.pointer(mouse) - edge.startPointer))
        }
        onReleased: root.drop()
        onCanceled: root.drop()
        onDoubleClicked: Settings.setColumnShare(0)

        Rectangle {
            visible: edge.containsMouse || edge.pressed
            x: edge.side < 0 ? parent.width - width : 0
            width: Theme.borderWidth * 2
            height: parent.height
            radius: width / 2
            color: edge.pressed ? Theme.accent : Theme.outline
        }

        AppToolTip {
            text: qsTr("Drag to change the width · double-click for the default")
            visible: edge.containsMouse && !edge.pressed
        }
    }

    Edge {
        id: leftEdge
        objectName: "columnEdgeLeft"
        side: -1
    }

    Edge {
        id: rightEdge
        objectName: "columnEdgeRight"
        side: 1
    }
}
