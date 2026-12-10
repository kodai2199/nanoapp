pragma ComponentBehavior: Bound
import QtQuick
import NanoApp.Bridge

// The last refusal the banner shows: what was asked, why not, and the bench as it was then; it goes when its
// cause is gone. Not drawn: the screen reads `message` and hands it to the banners.
Item {
    id: root

    // A message that is not a field's: the last refusal.
    property string message
    property string action
    property string code
    property string detail
    property string world

    // `sentence` is the refusal for `action`, `code` and `detail`, as the screen tells it.
    function show(action, code, detail, sentence) {
        root.action = action
        root.code = code
        root.detail = detail
        root.world = root.worldNow()
        root.message = sentence
    }

    // What a refusal can name: instruments and their states, channels and limits (not the readings).
    function worldNow() {
        return JSON.stringify([Bench.instruments.map(item => [item.name, item.state]),
                               Bench.roles.map(item => [item.name, item.channel, item.limitsState, item.accepted])])
    }

    // The banner goes when its cause is gone: a wait ends, a channel is at zero, an instrument is connected,
    // or what it names changed.
    function causeGone() {
        switch (root.code) {
        case "busy":
            return !Bench.zeroing && !Bench.roles.some(item => item.walking)
        case "output-not-zero":
            return !Bench.roles.some(item => item.away)
        case "not-connected":
            return Bench.instruments.find(item => item.name === root.detail)?.state === "connected"
        default:
            return root.worldNow() !== root.world
        }
    }

    function check() {
        if (root.message !== "" && root.causeGone())
            root.message = ""
    }

    Connections {
        target: Bench
        function onRolesChanged() { root.check() }
        function onInstrumentsChanged() { root.check() }
        function onZeroingChanged() { root.check() }
        function onDone(action) {
            if (root.message !== "" && action === root.action)
                root.message = ""
        }
        function onActiveChanged() { root.message = "" }
    }
}
