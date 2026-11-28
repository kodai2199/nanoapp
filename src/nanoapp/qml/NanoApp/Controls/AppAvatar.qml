import QtQuick
import NanoApp.Theme

// A round badge with initials. tone: "accent" (the chosen person) or "neutral" (everyone else).
Rectangle {
    id: root

    property string initials
    property string tone: "neutral"
    property int size: Theme.avatarSize
    readonly property bool accented: tone === "accent"

    implicitWidth: size
    implicitHeight: size
    radius: Theme.radiusFull
    color: accented ? Theme.accent : Theme.badgeFill
    border.width: accented ? 0 : Theme.borderWidth
    border.color: Theme.divider
    Accessible.ignored: true

    Text {
        anchors.centerIn: parent
        width: parent.width
        horizontalAlignment: Text.AlignHCenter
        elide: Text.ElideRight
        text: root.initials
        color: root.accented ? Theme.accentContrast : Theme.textSecondary
        font.family: Theme.fontFamily
        font.pixelSize: root.size > Theme.avatarSizeSmall ? Theme.textDetail : Theme.textCaps
        font.weight: Theme.weightBold
    }
}
