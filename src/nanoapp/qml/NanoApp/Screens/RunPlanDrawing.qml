pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Shapes
import NanoApp.Theme

// The levels a run will set, drawn small: one line for each entry of `paths`
// (`{levels, color, dashed}`, the levels in the order the run sets them), each scaled to its own
// range. A level that never changes runs through the middle. Only the turns of a path are drawn.
// A path that turns back more often than a line can show (a drain swept on every row of a map) is drawn
// as the band it fills: a faint area between its lowest and highest level, edged by dotted lines.
Item {
    id: root

    property var paths: []
    readonly property real inset: 3

    // first, last and every turn of `levels` (a monotone stretch is a straight line), with
    // x as the share of the whole path
    function points(levels, width, height): var {
        const count = levels.length
        if (count === 0)
            return []
        if (count === 1)
            return [Qt.point(root.inset, root.inset + height / 2), Qt.point(root.inset + width, root.inset + height / 2)]
        const low = Math.min(...levels)
        const high = Math.max(...levels)
        const found = []
        for (let at = 0; at < count; at++) {
            const before = at > 0 ? levels[at] - levels[at - 1] : 0
            const after = at < count - 1 ? levels[at + 1] - levels[at] : 0
            if (at === 0 || at === count - 1 || (before > 0) !== (after > 0) || (before === 0) !== (after === 0)) {
                const x = count > 1 ? at / (count - 1) * width : 0
                const y = high > low ? height - (levels[at] - low) / (high - low) * height : height / 2
                found.push(Qt.point(root.inset + x, root.inset + y))
            }
        }
        return found
    }

    // Turns back (up then down, or down then up) closer than this many pixels apart: drawn as a band.
    readonly property real bandBelow: 8

    function reversals(levels): int {
        let count = 0
        let sign = 0
        for (let at = 1; at < levels.length; at++) {
            const step = Math.sign(levels[at] - levels[at - 1])
            if (step === 0)
                continue
            if (sign !== 0 && step !== sign)
                count++
            sign = step
        }
        return count
    }

    // A small drawing of a long file (`thin`): its first levels, as many turns as fit, not a band.
    property bool thin: false
    function fitted(levels): var {
        if (!root.thin || !root.banded(levels))
            return levels
        const room = Math.floor((root.width - root.inset * 2) / root.bandBelow)
        let turns = 0
        let sign = 0
        for (let at = 1; at < levels.length; at++) {
            const step = Math.sign(levels[at] - levels[at - 1])
            if (step === 0)
                continue
            if (sign !== 0 && step !== sign && ++turns > room)
                return levels.slice(0, at)
            sign = step
        }
        return levels
    }
    function banded(levels): bool {
        return root.reversals(levels) * root.bandBelow > root.width - root.inset * 2
    }

    Repeater {
        model: root.paths

        Shape {
            id: shape

            required property var modelData

            anchors.fill: parent
            preferredRendererType: Shape.CurveRenderer

            readonly property var levels: root.fitted(shape.modelData.levels ?? [])
        readonly property bool band: root.banded(shape.levels)
            readonly property real x0: root.inset
            readonly property real x1: root.width - root.inset
            readonly property real y0: root.inset
            readonly property real y1: root.height - root.inset

            // The band: the area the path sweeps, faint, and its two edges dotted.
            ShapePath {
                strokeColor: Theme.clear
                fillColor: shape.band ? Qt.alpha(shape.modelData.color, 0.14) : Theme.clear

                PathPolyline {
                    path: shape.band ? [Qt.point(shape.x0, shape.y0), Qt.point(shape.x1, shape.y0), Qt.point(shape.x1, shape.y1), Qt.point(shape.x0, shape.y1)] : []
                }
            }
            ShapePath {
                strokeColor: shape.band ? shape.modelData.color : Theme.clear
                strokeWidth: 1.5
                strokeStyle: ShapePath.DashLine
                dashPattern: [1, 3]
                fillColor: Theme.clear
                capStyle: ShapePath.RoundCap

                PathMultiline {
                    paths: shape.band ? [[Qt.point(shape.x0, shape.y0), Qt.point(shape.x1, shape.y0)], [Qt.point(shape.x0, shape.y1), Qt.point(shape.x1, shape.y1)]] : []
                }
            }
            ShapePath {
                strokeColor: shape.band ? Theme.clear : shape.modelData.color
                strokeWidth: 2
                strokeStyle: shape.modelData.dashed ? ShapePath.DashLine : ShapePath.SolidLine
                dashPattern: [4, 3]
                fillColor: Theme.clear
                capStyle: ShapePath.RoundCap
                joinStyle: ShapePath.RoundJoin

                PathPolyline {
                    path: shape.band ? [] : root.points(shape.levels, root.width - root.inset * 2, root.height - root.inset * 2)
                }
            }
        }
    }
}
