import QtQuick
import QtQuick.Layouts
import QtQuick.Shapes
import NanoApp.Theme

// A thin dashed rule across the width: the divider between the headings of a form.
Item {
    id: root

    implicitHeight: Theme.borderWidth
    Layout.fillWidth: true
    Layout.minimumWidth: 0

    Shape {
        anchors.fill: parent
        preferredRendererType: Shape.CurveRenderer

        ShapePath {
            strokeColor: Theme.dividerStrong
            strokeWidth: Theme.borderWidth
            strokeStyle: ShapePath.DashLine
            dashPattern: [3, 3]
            fillColor: Theme.clear
            startX: 0
            startY: root.height / 2

            PathLine {
                x: root.width
                y: root.height / 2
            }
        }
    }
}
