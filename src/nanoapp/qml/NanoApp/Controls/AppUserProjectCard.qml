import QtQuick
import QtQuick.Layouts
import NanoApp.Theme

// The card naming the user: whose it is (badge and name). The project is named by the header's crumb.
// It is a way into a small menu: a click, Enter and Space send `clicked` / `activated` (the screen opens it).
AppRow {
    id: root

    property string initials
    property string userName
    // Narrow side bar: the badge only (the name is the accessible name and the tooltip).
    property bool folded: false

    implicitWidth: folded ? Theme.sidebarFoldedWidth : Theme.sidebarWidth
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

        SelectionRing {
            visible: root.focusShown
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
            visible: !root.folded
            text: root.userName
            role: "name"
            elide: Text.ElideRight
            Layout.fillWidth: true
            Layout.alignment: Qt.AlignVCenter
        }
        Icon {
            visible: !root.folded
            name: "chevron-down"
            size: Theme.iconTiny
            color: Theme.textMuted
            Layout.alignment: Qt.AlignVCenter
        }
    }
    AppToolTip {
        text: root.userName
        visible: root.folded && root.hot
    }
}
