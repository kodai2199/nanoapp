import QtQuick
import NanoApp.Theme

// The keyboard focus ring: drawn by every interactive component, around its edge or just inside it.
Rectangle {
    // Corner radius of the control the ring belongs to.
    property real controlRadius: Theme.radiusMedium
    // True: the ring is drawn outside the control; false: inside its edge (for rows and lists).
    property bool outside: true

    objectName: "focusRing"
    anchors.fill: parent
    anchors.margins: outside ? -Theme.focusWidth : 0
    radius: outside ? controlRadius + Theme.focusWidth : controlRadius
    color: Theme.clear
    border.color: Theme.focus
    border.width: Theme.focusWidth
    antialiasing: true
}
