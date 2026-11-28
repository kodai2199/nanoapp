import QtQuick
import NanoApp.Theme

// One key cap. `small` is the status line's size; `onAccent` is for a cap inside an accent button.
Item {
    id: root

    property string text
    property bool small: false
    property bool onAccent: false
    readonly property int padding: small ? Theme.space1 : Theme.space2

    implicitHeight: small ? Theme.keyHeightSmall : Theme.keyHeight
    implicitWidth: Math.max(implicitHeight, label.implicitWidth + padding * 2)
    Accessible.ignored: true

    Rectangle {
        anchors.fill: parent
        radius: Theme.radiusSmall
        color: root.onAccent ? Theme.accentContrast : Theme.keyFill
        opacity: root.onAccent ? 0.16 : 1
    }
    // The cap's lower edge is a little thicker than the others.
    Rectangle {
        visible: !root.onAccent
        x: Theme.radiusSmall
        width: parent.width - Theme.radiusSmall * 2
        y: parent.height - Theme.borderWidth * 2
        height: Theme.borderWidth
        color: Theme.keyLine
    }
    Rectangle {
        anchors.fill: parent
        radius: Theme.radiusSmall
        color: Theme.clear
        border.width: Theme.borderWidth
        border.color: root.onAccent ? Theme.accentContrast : Theme.keyLine
        opacity: root.onAccent ? 0.4 : 1
    }
    Text {
        id: label

        anchors.centerIn: parent
        width: Math.min(implicitWidth, parent.width)
        elide: Text.ElideRight
        text: root.text
        color: root.onAccent ? Theme.accentContrast : Theme.textMuted
        font.family: Theme.fontFamily
        font.pixelSize: Theme.textCaps
        font.weight: Theme.weightMedium
    }
}
