import QtQuick
import QtQuick.Shapes
import NanoApp.Theme

// The app's mark: an accent rounded square with the white V-shaped transfer curve.
Item {
    id: root

    property int size: Theme.markSize
    // The curve is drawn on a grid of 24 units (the reference's 16 units, centred in the square).
    readonly property real unit: size / 24

    implicitWidth: size
    implicitHeight: size
    Accessible.ignored: true

    Rectangle {
        anchors.fill: parent
        radius: root.size * 0.3
        color: Theme.accent
    }
    Shape {
        anchors.fill: parent
        preferredRendererType: Shape.CurveRenderer

        ShapePath {
            strokeColor: Theme.markStroke
            strokeWidth: root.unit * 1.8
            fillColor: Theme.clear
            capStyle: ShapePath.RoundCap
            joinStyle: ShapePath.RoundJoin
            startX: root.unit * 6
            startY: root.unit * 7.5
            PathLine { x: root.unit * 11; y: root.unit * 16.5 }
            PathLine { x: root.unit * 12.2; y: root.unit * 13 }
            PathLine { x: root.unit * 18; y: root.unit * 9 }
        }
    }
}
