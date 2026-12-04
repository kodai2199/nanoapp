pragma ComponentBehavior: Bound
import QtQuick
import NanoApp.Theme
// Eight invisible handles round a window with our own frame: the system resizes it from
// each (`startSystemResize`), the cursor says so. They fill the parent, above its content;
// the top strip stops short of the window buttons and the right strip starts below them, so a
// click anywhere on Close closes (no top-right corner); gone when the window is maximized, full screen, or has the system's frame.
Item {
    id: root
    readonly property var win: Window.window
    anchors.fill: parent
    visible: Theme.ownFrame && win !== null && win.visibility === Window.Windowed
    component Handle: MouseArea {
        required property int edges
        acceptedButtons: Qt.LeftButton
        onPressed: root.win.startSystemResize(edges)
    }
    Handle {
        objectName: "resizeTop"
        edges: Qt.TopEdge
        cursorShape: Qt.SizeVerCursor
        anchors { left: parent.left; right: parent.right; top: parent.top }
        anchors.leftMargin: Theme.resizeCorner
        anchors.rightMargin: Theme.titleInsetRight
        height: Theme.resizeEdge
    }
    Handle {
        objectName: "resizeBottom"
        edges: Qt.BottomEdge
        cursorShape: Qt.SizeVerCursor
        anchors { left: parent.left; right: parent.right; bottom: parent.bottom }
        anchors.leftMargin: Theme.resizeCorner
        anchors.rightMargin: Theme.resizeCorner
        height: Theme.resizeEdge
    }
    Handle {
        objectName: "resizeLeft"
        edges: Qt.LeftEdge
        cursorShape: Qt.SizeHorCursor
        anchors { top: parent.top; bottom: parent.bottom; left: parent.left }
        anchors.topMargin: Theme.resizeCorner
        anchors.bottomMargin: Theme.resizeCorner
        width: Theme.resizeEdge
    }
    Handle {
        objectName: "resizeRight"
        edges: Qt.RightEdge
        cursorShape: Qt.SizeHorCursor
        anchors { top: parent.top; bottom: parent.bottom; right: parent.right }
        anchors.topMargin: Theme.titleBarHeight
        anchors.bottomMargin: Theme.resizeCorner
        width: Theme.resizeEdge
    }
    Handle {
        objectName: "resizeTopLeft"
        edges: Qt.TopEdge | Qt.LeftEdge
        cursorShape: Qt.SizeFDiagCursor
        anchors { top: parent.top; left: parent.left }
        width: Theme.resizeCorner
        height: Theme.resizeCorner
    }
    Handle {
        objectName: "resizeBottomLeft"
        edges: Qt.BottomEdge | Qt.LeftEdge
        cursorShape: Qt.SizeBDiagCursor
        anchors { bottom: parent.bottom; left: parent.left }
        width: Theme.resizeCorner
        height: Theme.resizeCorner
    }
    Handle {
        objectName: "resizeBottomRight"
        edges: Qt.BottomEdge | Qt.RightEdge
        cursorShape: Qt.SizeFDiagCursor
        anchors { bottom: parent.bottom; right: parent.right }
        width: Theme.resizeCorner
        height: Theme.resizeCorner
    }
}
