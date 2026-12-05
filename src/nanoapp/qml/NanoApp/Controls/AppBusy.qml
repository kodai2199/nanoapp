pragma ComponentBehavior: Bound
import QtQuick
import NanoApp.Theme

// A busy indicator: the logo's "n" drawn dot by dot in `color`, without its tile. The unlit dots stay faint; the lit
// ones come on one after another, building the letter ("build", from 32 px), or a bright head runs along it with
// a tail ("trace", smaller, where building would be mush). One loop takes `LogoSpec.loaderPeriod`.
Item {
    id: root

    property bool running: true
    property color color: Theme.accent
    property int size: Theme.icon
    // Where the loop is, 0 to 1.
    property real phase: 0
    readonly property bool build: size >= 32
    // The faintest a dot is: the unlit ones stay there, the lit ones start from it.
    readonly property real dim: 0.14
    // How much a dot swells at its peak.
    readonly property real swell: 0.3
    // What the item shows is the lattice and the most a dot swells to, not the logo's whole box: with its padding
    // the letter would be 10 px at 16 px.
    readonly property real origin: LogoSpec.flatDots[0].x
    readonly property real reach: Math.max(...LogoSpec.flatDots.map(d => d.r)) * (1 + swell)
    readonly property real span: Math.max(...LogoSpec.flatDots.map(d => d.x)) - origin + 2 * reach
    readonly property real unit: size / span

    // How lit the dot of stroke index `stroke` is (0 to 1) at `at` in the loop, and how much it swells (0 to 1).
    function brightness(stroke, at) {
        if (build) {
            const start = 0.045 * stroke
            const rise = Math.min(1, Math.max(0, (at - start) / 0.05))
            const fall = Math.min(1, Math.max(0, (at - (0.6 + 0.03 * stroke)) / 0.06))
            return rise * (1 - fall)
        }
        const behind = at * (LogoSpec.strokeCount + 3) - stroke
        return Math.max(0, 1 - behind / 4) * (behind >= 0 ? 1 : 0)
    }
    function swelling(stroke, at) {
        if (build) {
            const into = (at - 0.045 * stroke) / 0.12
            return into >= 0 && into <= 1 ? Math.sin(Math.PI * into) : 0
        }
        const behind = at * (LogoSpec.strokeCount + 3) - stroke
        return behind >= 0 && behind < 1 ? Math.sin(Math.PI * behind) : 0
    }

    implicitWidth: size
    implicitHeight: size
    visible: running
    Accessible.ignored: true

    Repeater {
        model: LogoSpec.flatDots

        Rectangle {
            id: dot

            required property var modelData
            readonly property bool lit: modelData.stroke >= 0
            readonly property real grown: modelData.r * (1 + (lit ? root.swell * root.swelling(modelData.stroke, root.phase) : 0))

            x: (modelData.x - root.origin + root.reach) * root.unit - width / 2
            y: (modelData.y - root.origin + root.reach) * root.unit - height / 2
            width: grown * 2 * root.unit
            height: width
            radius: width / 2
            color: root.color
            opacity: root.dim + (lit ? root.brightness(modelData.stroke, root.phase) : 0) * (1 - root.dim)
        }
    }
    NumberAnimation on phase {
        from: 0
        to: 1
        duration: LogoSpec.loaderPeriod
        loops: Animation.Infinite
        running: root.running && root.visible
    }
}
