import QtQuick
import QtQuick.Layouts
import NanoApp.Theme

// A small tag. tone: "accent", "neutral", "success", "warning" or "danger" (a tinted fill).
Rectangle {
    id: root

    property string text
    property string tone: "accent"

    implicitHeight: Theme.tagHeight
    implicitWidth: label.implicitWidth + Theme.space2 * 2
    radius: Theme.radiusFull
    color: tone === "accent" ? Theme.surfaceCard
        : tone === "success" ? Theme.successSurface
        : tone === "warning" ? Theme.warningSurface
        : tone === "danger" ? Theme.dangerSurface : Theme.surfaceSide
    border.width: Theme.borderWidth
    border.color: tone === "accent" ? Theme.accentRing
        : tone === "success" ? Theme.clear
        : tone === "warning" ? Theme.warningLine
        : tone === "danger" ? Theme.danger : Theme.divider
    // A tag never elides: it keeps its width and what sits beside it gives way.
    Layout.minimumWidth: implicitWidth
    Accessible.role: Accessible.StaticText
    Accessible.name: text

    Text {
        id: label

        anchors.centerIn: parent
        text: root.text
        color: root.tone === "accent" ? Theme.accentText
            : root.tone === "success" ? Theme.success
            : root.tone === "warning" ? Theme.warning
        : root.tone === "danger" ? Theme.danger : Theme.textSecondary
        font.family: Theme.fontFamily
        font.pixelSize: Theme.textCaps
        font.weight: Theme.weightBold
    }
}
