import QtQuick
import QtQuick.Layouts
import NanoApp.Theme

// A row of the side bar: an icon or a user's badge, a title, a line under it, a trailing text and key caps.
AppRow {
    id: root

    property string title
    property string subtitle
    property string iconName
    property string initials
    property string trailingText
    // The text role of the title: "body" or "strong" by default, "detail" for a long line.
    property string titleRole: small ? "body" : "strong"  // lint-ok: a role, not shown
    // Narrow side bar: only the icon shows, and the tooltip says the rest.
    property bool folded: false
    readonly property string tipText: subtitle !== "" ? title + " · " + subtitle : title
    // A run goes: a dot beside the title says so.
    property bool running: false
    readonly property alias runningDot: runningDotMark
    property var keys: []
    // 34 high instead of 44, for the quiet actions ("New user", "Settings").
    property bool small: false
    // Why it is disabled, shown as tooltip.
    property string disabledReason

    implicitHeight: small ? Theme.navRowHeightSmall : Theme.navRowHeight
    implicitWidth: folded ? Theme.sidebarFoldedWidth : Theme.sidebarWidth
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

        SelectionRing {
            visible: root.focusShown
        }
    }

    contentItem: RowLayout {
        spacing: root.folded ? 0 : Theme.space3

        Item {
            visible: root.folded
            Layout.fillWidth: true
        }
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

            // Folded, the title and its dot are gone: the dot sits on the icon.
            Rectangle {
                visible: root.running && root.folded
                width: Theme.stateDotSize
                height: Theme.stateDotSize
                radius: width / 2
                color: Theme.accent
                anchors.right: parent.right
                anchors.top: parent.top
            }
        }
        ColumnLayout {
            visible: !root.folded
            spacing: 0
            Layout.fillWidth: true
            Layout.minimumWidth: 0
            Layout.alignment: Qt.AlignVCenter

            RowLayout {
                spacing: Theme.space2
                Layout.fillWidth: true
                Layout.minimumWidth: 0

                AppLabel {
                    text: root.title
                    role: root.titleRole
                    font.weight: root.small ? Theme.weightMedium : Theme.weightBold
                    color: !root.enabled ? Theme.textDisabled : root.small && !root.selected ? Theme.textSecondary : Theme.text
                    Layout.fillWidth: true
                }
                // A run goes: the dot is by the title, not a column of its own (that would cut the line under it).
                Rectangle {
                    id: runningDotMark

                    visible: root.running && !root.folded
                    implicitWidth: Theme.stateDotSize
                    implicitHeight: Theme.stateDotSize
                    radius: width / 2
                    color: Theme.accent
                    Layout.alignment: Qt.AlignVCenter
                }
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
            visible: root.trailingText !== "" && !root.folded
            text: root.trailingText
            role: "detail"
            color: root.enabled ? Theme.textMuted : Theme.textDisabled
            // The "more" button sits over this text while it is shown.
            opacity: root.menuVisible ? 0 : 1
            Layout.maximumWidth: root.width * 0.3
            Layout.alignment: Qt.AlignVCenter
        }
        AppKeys {
            visible: root.keys.length > 0 && !root.folded
            opacity: root.menuVisible ? 0 : 1
            keys: root.keys
            small: root.small
            Layout.alignment: Qt.AlignVCenter
        }
        Item {
            visible: root.folded
            Layout.fillWidth: true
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
    AppToolTip {
        objectName: "navTip"
        text: root.tipText
        visible: root.folded && root.enabled && (reasonHover.hovered || root.visualFocus)
    }
}
