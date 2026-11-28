import QtQuick
import QtQuick.Controls.Basic
import NanoApp.Theme

ToolTip {
    id: control
    delay: Theme.durationNormal * 2
    padding: Theme.space2
    font.family: Theme.fontFamily
    font.pixelSize: Theme.textDetail

    contentItem: Text {
        text: control.text
        font: control.font
        color: Theme.surface
        wrapMode: Text.Wrap
    }
    background: Rectangle {
        color: Theme.text
        radius: Theme.radiusSmall
    }
}
