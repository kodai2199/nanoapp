import QtQuick
import QtQuick.Layouts
import NanoApp.Theme

// The card naming the user: whose it is (badge and name). The project is named by the header's crumb.
// It is a way into a small menu: a click, Enter and Space send `clicked` / `activated` (the screen opens it).
RowControl {
    id: root

    property string initials
    property string userName

    implicitWidth: Theme.sidebarWidth
    implicitHeight: column.implicitHeight + Theme.space3 * 2
    accessibleTitle: userName
    Accessible.role: Accessible.Button
    // Space acts as Enter does.
    Keys.onSpacePressed: activated()
    padding: Theme.space3

    background: Rectangle {
        radius: Theme.radiusLarge
        color: root.down ? Theme.surfacePressed : root.hot ? Theme.surfaceHover : Theme.surfaceCard
        border.width: Theme.borderWidth
        border.color: root.focusShown ? Theme.accent : root.hot ? Theme.dividerStrong : Theme.divider

        Rectangle {
            objectName: "selectionRing"
            visible: root.focusShown
            anchors.fill: parent
            anchors.margins: -Theme.selectionRingWidth
            radius: parent.radius + Theme.selectionRingWidth
            color: Theme.clear
            border.width: Theme.selectionRingWidth
            border.color: Theme.accentRing
            z: -1
        }
    }

    contentItem: RowLayout {
        id: column

        spacing: Theme.space3

        AppAvatar {
            initials: root.initials
            tone: "accent"
            Layout.alignment: Qt.AlignVCenter
        }
        AppLabel {
            text: root.userName
            role: "name"
            elide: Text.ElideRight
            Layout.fillWidth: true
            Layout.alignment: Qt.AlignVCenter
        }
        Icon {
            name: "chevron-down"
            size: Theme.iconTiny
            color: Theme.textMuted
            Layout.alignment: Qt.AlignVCenter
        }
    }
}
