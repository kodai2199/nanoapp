import QtQuick
import NanoApp.Bridge

// Tells the user, outside the window, that the queue holds or ends: the window asks for
// attention (taskbar) and `Notifier` sends a desktop notification (it stays quiet while the
// app is the active window, or with the Settings switch off). A run on its own tells nothing.
// Visible only to the engine: no pixels.
Item {
    id: root
    objectName: "queueTelling"
    visible: false

    // The window to ask attention for.
    property var window: null
    // Times the window was asked for attention (for tests).
    property int alerts: 0

    // What was last seen while the queue was on and not held: the run it was at, and how many.
    property int lastPosition: 0
    property int lastTotal: 0
    property bool wasOn: false
    property bool wasHeld: false
    // Clear the queue was pressed while a run went: its ending is the person's doing, not news.
    property bool cleared: false

    function look() {
        const holds = Queue.held.code !== undefined
        if (holds && !root.wasHeld)
            root.tellHeld()
        else if (root.wasOn && !root.wasHeld && !Queue.on && !holds && root.lastTotal >= 2 && !root.cleared)
            root.tellDone()
        root.remember()
    }

    function remember() {
        const holds = Queue.held.code !== undefined
        if (Queue.on && !holds) {
            root.lastPosition = Queue.position
            root.lastTotal = Queue.total
        } else if (!Queue.on) {
            root.lastPosition = 0
            root.lastTotal = 0
        }
        if (!Queue.on)
            root.cleared = false
        root.wasOn = Queue.on
        root.wasHeld = holds
    }

    function tellHeld() {
        const parameters = Run.experiment.parameters ?? []
        const why = ExperimentWords.heldText(Queue.held, parameters)
        // A run waits only when the one that held was not the last.
        const known = root.lastPosition >= 1 && root.lastPosition < root.lastTotal
        const waits = known ? qsTr("Run %1 of %2 waits.").arg(root.lastPosition + 1).arg(root.lastTotal) : ""
        root.attract()
        const lines = ExperimentWords.changedLines(Queue.held)
        const told = waits !== "" && why !== "" ? waits + " " + why : waits + why
        Notifier.send(qsTr("Queue held"), lines.length > 0 ? told + "\n" + lines.join("\n") : told)
    }

    function tellDone() {
        const total = root.lastTotal
        root.attract()
        Notifier.send(qsTr("Queue done"), qsTr("%n runs", "", total))
    }

    function attract() {
        if (root.window)
            root.window.alert(0)
        root.alerts += 1
    }

    Component.onCompleted: root.remember()

    Connections {
        target: Queue
        function onHeldChanged() { root.look() }
        function onOnChanged() { root.look() }
        function onPositionChanged() { root.look() }
        function onTotalChanged() { root.look() }
        function onDone(action, detail) {
            if (action === "clear" && Queue.on)
                root.cleared = true
        }
    }
}
