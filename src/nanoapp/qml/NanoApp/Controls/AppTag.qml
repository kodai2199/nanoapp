import QtQuick
import QtQuick.Layouts
import NanoApp.Theme

// A small tag. tone: "accent" or "neutral".
Rectangle {
    id: root

    property string text
    property string tone: "accent"

    implicitHeight: Theme.tagHeight
    implicitWidth: label.implicitWidth + Theme.space2 * 2
    radius: Theme.radiusSmall
    color: tone === "accent" ? Theme.surfaceCard : Theme.surfaceSide
    border.width: Theme.borderWidth
    border.color: tone === "accent" ? Theme.accentRing : Theme.divider
    // A tag never elides: it keeps its width and what sits beside it gives way.
    Layout.fillWidth: false
    Layout.minimumWidth: implicitWidth
    Accessible.role: Accessible.StaticText
    Accessible.name: text

    Text {
        id: label

        anchors.centerIn: parent
        text: root.text
        color: root.tone === "accent" ? Theme.accentText : Theme.textSecondary
        font.family: Theme.fontFamily
        font.pixelSize: Theme.textCaps
        font.weight: Theme.weightBold
    }
}
