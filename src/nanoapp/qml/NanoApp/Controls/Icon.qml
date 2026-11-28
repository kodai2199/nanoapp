import QtQuick
import NanoApp.Theme

// A Lucide icon from the `icons` image provider, drawn in a theme colour.
Image {
    id: root

    property string name
    property color color: Theme.text
    property int size: Theme.icon

    // Ask for the picture in device pixels, show it in logical ones.
    readonly property real pixels: Math.round(size * Screen.devicePixelRatio)

    source: name ? "image://icons/" + name + "?color=" + encodeURIComponent(color.toString())
        + "&size=" + pixels : ""
    width: size
    height: size
    fillMode: Image.PreserveAspectFit
    smooth: true
    Accessible.ignored: true
}
