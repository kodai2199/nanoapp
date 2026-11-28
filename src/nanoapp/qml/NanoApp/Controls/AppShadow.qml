pragma ComponentBehavior: Bound
import QtQuick
import NanoApp.Theme

// A soft shadow under an item, from a few stacked rounded rectangles (no shader). Put it as a child
// of the item (`target: parent`, drawn behind it) or beside it. Nothing is drawn in front of the target.
Item {
    id: root

    property Item target: parent
    property real radius: Theme.radiusLargeFrame
    readonly property int layers: 8

    anchors.fill: target
    z: -1
    enabled: false
    Accessible.ignored: true

    Repeater {
        model: root.layers

        Rectangle {
            required property int index
            readonly property real grow: Theme.shadowSpread * index / root.layers

            x: -grow
            y: -grow + Theme.shadowOffset
            width: root.width + grow * 2
            height: root.height + grow * 2
            radius: root.radius + grow
            color: Theme.shadowColor
            opacity: 1 / root.layers
        }
    }
}
