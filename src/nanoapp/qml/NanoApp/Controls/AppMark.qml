pragma ComponentBehavior: Bound
import QtQuick
import NanoApp.Theme

// The app's mark: the lit "n" on a lattice of dots, on a dark rounded square. From 48 px up the dots carry the
// scan's brightness noise; below it only blurs, so the flat dots are drawn. All of it is read from LogoSpec.
Item {
    id: root

    property int size: Theme.markSize
    // One unit of the logo's box, in pixels.
    readonly property real unit: size / LogoSpec.box

    implicitWidth: size
    implicitHeight: size
    Accessible.ignored: true

    Rectangle {
        anchors.fill: parent
        radius: LogoSpec.tileRadius * root.unit
        color: LogoSpec.tile
    }
    Repeater {
        model: root.size >= 48 ? LogoSpec.dots : LogoSpec.flatDots

        Rectangle {
            id: dot

            required property var modelData

            x: (modelData.x - modelData.r) * root.unit
            y: (modelData.y - modelData.r) * root.unit
            width: modelData.r * 2 * root.unit
            height: width
            radius: width / 2
            color: LogoSpec.dot
            opacity: modelData.opacity
        }
    }
}
