import QtQuick
import NanoApp.Theme
// An empty stretch of the title bar: dragging it moves the window, a double click toggles
// maximized. Declare it first in what it covers (under the controls, which keep their
// clicks). It does nothing when the window has no frame of ours (`Theme.ownFrame`): the
// system does it then.
MouseArea {
    id: root
    readonly property var win: Window.window
    // Sent when the window was asked to move or to toggle (the system does the work).
    signal moveRequested
    signal toggleRequested
    property point origin
    property bool moving: false
    enabled: Theme.ownFrame && win !== null
    acceptedButtons: Qt.LeftButton
    onPressed: mouse => {
        root.origin = Qt.point(mouse.x, mouse.y)
        root.moving = false
    }
    onPositionChanged: mouse => {
        // Past the system's drag distance: the system takes the window from here.
        if (root.pressed && !root.moving
                && Math.hypot(mouse.x - root.origin.x, mouse.y - root.origin.y) > Application.styleHints.startDragDistance) {
            root.moving = true
            root.moveRequested()
            root.win.startSystemMove()
        }
    }
    onDoubleClicked: {
        root.toggleRequested()
        if (root.win.visibility === Window.Maximized)
            root.win.showNormal()
        else
            root.win.showMaximized()
    }
}
