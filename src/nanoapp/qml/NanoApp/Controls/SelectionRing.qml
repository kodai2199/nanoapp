import QtQuick
import NanoApp.Theme

// The soft accent ring round a card or row that has the keyboard (or is being chosen), drawn
// outside its background; the parent is that background.
Rectangle {
    objectName: "selectionRing"
    anchors.fill: parent
    anchors.margins: -Theme.selectionRingWidth
    radius: ((parent as Rectangle)?.radius ?? 0) + Theme.selectionRingWidth
    color: Theme.clear
    border.width: Theme.selectionRingWidth
    border.color: Theme.accentRing
    z: -1
}
