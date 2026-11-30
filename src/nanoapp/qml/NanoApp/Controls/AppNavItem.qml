import QtQuick
import QtQuick.Layouts
import NanoApp.Theme

// A row of the side bar: an icon or a person's badge, a title, a line under it, a trailing text and key caps.
RowControl {
    id: root

    property string title
    property string subtitle
    property string iconName
    property string initials
    property string trailingText
    // A run goes: a dot beside the title says so.
    property bool running: false
    property var keys: []
    // 34 high instead of 44, for the quiet actions ("New user", "Settings").
    property bool small: false
    // Why it is disabled, shown as tooltip.
    property string disabledReason

    implicitHeight: small ? Theme.navRowHeightSmall : Theme.navRowHeight
    implicitWidth: Theme.sidebarWidth
    accessibleTitle: title
    Accessible.description: subtitle
    Layout.fillWidth: true
    Layout.minimumWidth: 0

    background: Rectangle {
        radius: Theme.radiusMedium
        color: root.selected ? Theme.accentSoft : root.down ? Theme.surfacePressed
            : root.hot || root.focusShown ? Theme.surfaceHover : Theme.clear
        border.width: root.selected || root.focusShown ? Theme.borderWidth : 0
        border.color: Theme.accent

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
        spacing: Theme.space3

        AppAvatar {
            visible: root.initials !== ""
            initials: root.initials
            tone: root.selected ? "accent" : "neutral"
            Layout.alignment: Qt.AlignVCenter
        }
        Icon {
            visible: root.initials === "" && root.iconName !== ""
            name: root.iconName
            size: Theme.iconMedium
            color: !root.enabled ? Theme.textDisabled : root.selected ? Theme.accent : Theme.textMuted
            Layout.alignment: Qt.AlignVCenter
        }
        ColumnLayout {
            spacing: 0
            Layout.fillWidth: true
            Layout.minimumWidth: 0
            Layout.alignment: Qt.AlignVCenter

            AppLabel {
                text: root.title
                role: root.small ? "body" : "strong"
                font.weight: root.small ? Theme.weightMedium : Theme.weightBold
                color: !root.enabled ? Theme.textDisabled : root.small && !root.selected ? Theme.textSecondary : Theme.text
                Layout.fillWidth: true
            }
            AppLabel {
                visible: root.subtitle !== ""
                text: root.subtitle
                role: "detail"
                color: root.enabled ? Theme.textMuted : Theme.textDisabled
                Layout.fillWidth: true
            }
        }
        AppLabel {
            visible: root.trailingText !== ""
            text: root.trailingText
            role: "detail"
            color: root.enabled ? Theme.textMuted : Theme.textDisabled
            // The "more" button sits over this text while it is shown.
            opacity: root.menuVisible ? 0 : 1
            Layout.maximumWidth: root.width * 0.3
            Layout.alignment: Qt.AlignVCenter
        }
        Rectangle {
            objectName: "runningDot"
            visible: root.running
            implicitWidth: Theme.stateDotSize
            implicitHeight: Theme.stateDotSize
            radius: width / 2
            color: Theme.accent
            Layout.alignment: Qt.AlignVCenter
        }
        AppKeys {
            visible: root.keys.length > 0
            opacity: root.menuVisible ? 0 : 1
            keys: root.keys
            small: root.small
            Layout.alignment: Qt.AlignVCenter
        }
    }

    leftPadding: Theme.space2
    rightPadding: Theme.space2

    HoverHandler {
        id: reasonHover
    }
    AppToolTip {
        text: root.disabledReason
        visible: reasonHover.hovered && !root.enabled && root.disabledReason !== ""
    }
}
