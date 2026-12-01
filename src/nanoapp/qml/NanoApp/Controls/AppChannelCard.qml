import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import NanoApp.Theme

// A card that holds controls (it is not a button): title and tag on the first line, a subtitle, and
// whatever is declared inside, in a column. It shows the selection look (accent border and soft ring)
// while any item inside it has the active focus.
Control {
    id: root

    property string title
    property string subtitle
    property string tag
    // The tone of the tag, as AppTag takes it (any word it does not know, and empty, is neutral).
    property string tagTone
    // A second, quiet tag beside the first (a card that is locked says so); empty: none.
    property string badge
    // Its objectName, so a screen's tests can find it.
    property string badgeName: "cardBadge" // lint-ok: an object name, not shown
    default property alias content: slot.data
    // True while the active focus is on the card or on something inside it.
    readonly property bool within: Window.window !== null && holds(Window.window.activeFocusItem)

    function holds(item: var): bool {
        for (let found = item; found; found = found.parent) {
            if (found === root)
                return true
        }
        return false
    }

    implicitWidth: Theme.cardMinWidth
    leftPadding: Theme.space5 - Theme.space1
    rightPadding: Theme.space5 - Theme.space1
    topPadding: Theme.space4
    bottomPadding: Theme.space3 + Theme.space1 / 2
    Accessible.role: Accessible.Grouping
    Accessible.name: title

    background: Rectangle {
        radius: Theme.radiusLarge
        color: root.within ? Theme.accentSoft : Theme.surfaceCard
        border.width: Theme.borderWidth
        border.color: root.within ? Theme.accent : Theme.divider

        Rectangle {
            objectName: "selectionRing"
            visible: root.within
            anchors.fill: parent
            anchors.margins: -Theme.selectionRingWidth
            radius: parent.radius + Theme.selectionRingWidth
            color: Theme.clear
            border.width: Theme.selectionRingWidth
            border.color: Theme.accentRing
            z: -1
        }
    }

    contentItem: ColumnLayout {
        spacing: Theme.space1 / 2

        RowLayout {
            spacing: Theme.space2
            Layout.fillWidth: true
            Layout.preferredHeight: Theme.controlHeightSmall

            AppLabel {
                text: root.title
                role: "card"
                Layout.fillWidth: true
                Layout.alignment: Qt.AlignVCenter
            }
            AppTag {
                visible: root.tag !== ""
                text: root.tag
                tone: root.tagTone
                Layout.alignment: Qt.AlignVCenter
            }
            AppTag {
                objectName: root.badgeName
                visible: root.badge !== ""
                text: root.badge
                tone: "neutral"
                Layout.alignment: Qt.AlignVCenter
            }
        }
        AppLabel {
            visible: root.subtitle !== ""
            text: root.subtitle
            color: Theme.textMuted
            Layout.fillWidth: true
            Layout.preferredHeight: Theme.tagHeight
        }
        ColumnLayout {
            id: slot

            spacing: Theme.space3
            Layout.fillWidth: true
            Layout.fillHeight: true
            Layout.topMargin: Theme.space3 - Theme.space1 / 2
        }
    }
}
