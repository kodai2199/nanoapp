pragma ComponentBehavior: Bound
import QtQuick
import NanoApp.Bridge
import NanoApp.Screens

// The last refusal the banner shows: what was asked, why not, and the bench as it was then; it goes when its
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

    // What a refusal can name: instruments and their states, channels and limits (not the readings).
    function worldNow() {
        return JSON.stringify([Bench.instruments.map(item => [item.name, item.state]),
                               Bench.roles.map(item => [item.name, item.channel, item.limitsState, item.accepted])])
    }

    // The banner goes when its cause is gone: a wait ends, a channel is at zero, an instrument is connected,
    // or what it names changed.
    function causeGone() {
        switch (root.problem.code) {
        case "busy":
            return !Bench.zeroing && !Bench.roles.some(item => item.walking)
        case "output-not-zero":
            return !Bench.roles.some(item => item.away)
        case "not-connected":
            return Bench.instruments.find(item => item.name === root.problem.facts.instrument)?.state === "connected"
        default:
            return root.worldNow() !== root.world
        }
    }

    function check() {
        if (root.shown && root.causeGone())
            root.shown = false
    }

    Connections {
        target: Bench
        function onRolesChanged() { root.check() }
        function onInstrumentsChanged() { root.check() }
        function onZeroingChanged() { root.check() }
        function onDone(action) {
            if (root.shown && action === root.action)
                root.shown = false
        }
        function onActiveChanged() { root.shown = false }
    }
}
