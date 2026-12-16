pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Shapes
import NanoApp.Theme

// The levels a run will set, drawn small: one line for each entry of `paths`
// (`{levels, color, dashed}`, the levels in the order the run sets them), each scaled to its own
// range. A level that never changes runs through the middle. Only the turns of a path are drawn.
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

    Repeater {
        model: root.paths

        Shape {
            id: shape

            required property var modelData

            anchors.fill: parent
            preferredRendererType: Shape.CurveRenderer

            ShapePath {
                strokeColor: shape.modelData.color
                strokeWidth: 2
                strokeStyle: shape.modelData.dashed ? ShapePath.DashLine : ShapePath.SolidLine
                dashPattern: [4, 3]
                fillColor: Theme.clear
                capStyle: ShapePath.RoundCap
                joinStyle: ShapePath.RoundJoin

                PathPolyline {
                    path: root.points(shape.modelData.levels ?? [], root.width - root.inset * 2, root.height - root.inset * 2)
                }
            }
        }
    }
}
