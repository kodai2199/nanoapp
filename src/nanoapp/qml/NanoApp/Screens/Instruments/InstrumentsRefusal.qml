pragma ComponentBehavior: Bound
import QtQuick
import NanoApp.Bridge
import NanoApp.Screens

// The last refusal the banner shows: what was asked, why not, and the instruments as it was then; it goes when its
// cause is gone. Not drawn: the screen reads `message` and hands it to the banners.
Item {
    id: root

    // A message that is not a field's: the last refusal.
    // The refusal is kept as the bridge said it: `message` follows the language.
    property bool shown: false
    readonly property string message: root.shown ? Messages.said(root.problem) : ""
    property string action
    property var problem: ({})
    property string world

    // The refusal of `action`: its `problem`.
    function show(action, problem) {
        root.action = action
        root.problem = problem
        root.world = root.worldNow()
        root.shown = true
    }

    function dismiss() {
        root.shown = false
    }

    // What a refusal can name: instruments, their states and what their channels are wired to.
    function worldNow() {
        return JSON.stringify(Instruments.instruments.map(item => [item.name, item.state, item.channelKinds.map(channel => [channel.name, channel.wiredTo])]))
    }

    // The banner goes when its cause is gone: a wait ends, an instrument is connected,
    // or what it names changed.
    function causeGone() {
        switch (root.problem.code) {
        case "busy":
            return !Instruments.zeroing
        case "runs-waiting":
            return Queue.waiting === 0
        case "in-run":
            return !Queue.on && !Instruments.lent
        case "not-connected":
            return Instruments.instruments.find(item => item.name === root.problem.facts.instrument)?.state === "connected"
        default:
            return root.worldNow() !== root.world
        }
    }

    function check() {
        if (root.shown && root.causeGone())
            root.shown = false
    }

    Connections {
        target: Queue
        function onWaitingChanged() { root.check() }
        function onOnChanged() { root.check() }
    }

    Connections {
        target: Instruments
        function onInstrumentsChanged() { root.check() }
        function onZeroingChanged() { root.check() }
        function onLentChanged() { root.check() }
        function onDone(action) {
            if (root.shown && action === root.action)
                root.shown = false
        }
        function onActiveChanged() { root.shown = false }
    }
}
