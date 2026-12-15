pragma Singleton
import QtQuick
import NanoApp.Bridge

// What the runs queue says about itself, for the chip of the title line and the line in the side bar.
QtObject {
    readonly property bool held: Queue.held.code !== undefined
    // A queue exists: runs wait, or it runs (or holds) by itself. An empty one, waiting for a run begun with Start,
    // does not show.
    readonly property bool exists: Queue.waiting > 0 || (Queue.on && (Queue.position > 0 || held || Queue.entries.length > 0))
    // "2 of 5": the run it is at, while it runs.
    readonly property string place: Queue.on && Queue.total > 0 ? qsTr("%1 of %2").arg(Queue.position).arg(Queue.total) : ""

    // "Runs queue · 2 of 5 · 3 waiting"; `short`: "2 of 5", or the number waiting.
    function line(short: bool): string {
        if (short)
            return place !== "" ? place : String(Queue.waiting)
        const parts = [qsTr("Runs queue")]
        if (place !== "")
            parts.push(place)
        parts.push(qsTr("%n waiting", "", Queue.waiting))
        return parts.join(" · ")
    }

    // The line in the side bar, short enough to stay whole there (the tooltip has the whole `line`): "Runs queue · 2 of 5",
    // or "Runs queue · 3 waiting" while no run is at its place. Folded: the same as `line(true)`.
    function dock(folded: bool): string {
        if (folded)
            return line(true)
        return qsTr("Runs queue") + " · " + (place !== "" ? place : qsTr("%n waiting", "", Queue.waiting))
    }
}
