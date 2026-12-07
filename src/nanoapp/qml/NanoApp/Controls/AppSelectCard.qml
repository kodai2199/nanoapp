import QtQuick
import QtQuick.Layouts
import NanoApp.Theme

// A selectable card: title and tag on the first line, a line with an icon, a number at the left and a date
// at the right at the foot. Selected: an accent border in a soft ring.
RowControl {
    id: root

    property string title
    property string subtitle
    property string iconName
    property string tag
    property string leftText
    property string rightText
    // Optional: round badge with these initials before the title (a user).
    property string initials
    // The choice under way: the accent ring stays on, as on a card with the keyboard on it.
    property bool chosen: false

    implicitHeight: Theme.cardHeight
    implicitWidth: Theme.cardMinWidth
    moreAtTop: true
    accessibleTitle: title
    Accessible.description: [subtitle, leftText, rightText].filter(s => s !== "").join(", ")
    leftPadding: Theme.space5 - Theme.space1
    rightPadding: Theme.space4
    topPadding: Theme.space4
    bottomPadding: Theme.space3 + Theme.space1 / 2

    background: Rectangle {
        radius: Theme.radiusLarge
        color: root.selected ? Theme.accentSoft : root.down ? Theme.surfacePressed : root.hot ? Theme.surfaceHover : Theme.surfaceCard
        border.width: Theme.borderWidth
        border.color: root.selected || root.focusShown || root.chosen ? Theme.accent : root.hot ? Theme.dividerStrong : Theme.divider

        Rectangle {
            objectName: "selectionRing"
            visible: root.focusShown || root.chosen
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
        spacing: Theme.space1

        RowLayout {
            spacing: Theme.space2
            Layout.fillWidth: true
            Layout.preferredHeight: Theme.controlHeightSmall

            AppAvatar {
                visible: root.initials !== ""
                initials: root.initials
                tone: root.selected ? "accent" : "neutral"
                size: Theme.avatarSizeSmall
                Layout.alignment: Qt.AlignVCenter
            }
            AppLabel {
                text: root.title
                role: "card"
                color: root.enabled ? Theme.text : Theme.textDisabled
                Layout.fillWidth: true
                Layout.maximumWidth: Math.ceil(implicitWidth)
                Layout.alignment: Qt.AlignVCenter
            }
            AppTag {
                visible: root.tag !== ""
                text: root.tag
                Layout.alignment: Qt.AlignVCenter
            }
            Item {
                Layout.fillWidth: true
            }
        }
        RowLayout {
            visible: root.subtitle !== ""
            spacing: Theme.space2 - Theme.space1 / 2
            Layout.fillWidth: true

            Icon {
                visible: root.iconName !== ""
                name: root.iconName
                size: Theme.iconTiny
                color: root.enabled ? Theme.textMuted : Theme.textDisabled
                Layout.alignment: Qt.AlignVCenter
            }
            AppLabel {
                text: root.subtitle
                color: root.enabled ? Theme.textMuted : Theme.textDisabled
                Layout.fillWidth: true
            }
        }
        Item {
            Layout.fillHeight: true
        }
        RowLayout {
            spacing: Theme.space2
            Layout.fillWidth: true

            AppLabel {
                text: root.leftText
                role: "strong"
                color: root.enabled ? Theme.text : Theme.textDisabled
                font.features: Theme.tabularDigits
                Layout.fillWidth: true
            }
            AppLabel {
                text: root.rightText
                role: "detail"
                color: root.enabled ? Theme.textMuted : Theme.textDisabled
                horizontalAlignment: Text.AlignRight
                Layout.fillWidth: true
            }
        }
    }
}
