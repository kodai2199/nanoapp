pragma ComponentBehavior: Bound

import QtQuick
import QtQuick.Layouts
import NanoApp.Theme

// A card for one instrument, a delegate of AppCardGrid like AppSelectCard: name and tag on the first
// line, the description and the address, and at the bottom the state (colour and words) with the
// channels as chips, or, when `actionText` is set, a small button instead of the chips.
// `status` is one of the AppStateDot states.
AppRow {
    id: root

    property string name
    property string status: "idle"
    property string tag
    // A second, quiet tag beside the first (a card that is locked says so); empty: none.
    property string badge
    property string description
    property string address
    property string statusText
    // The state in whole (when `statusText` is the short form of it): in the tooltip and in the accessible
    // description; empty: `statusText` is all of it.
    property string statusFull
    // More about the state (what the driver needs): in the tooltip and in the accessible description.
    property string statusNote
    // Why a connect failed, in words, on a line of its own (full-width card); empty: no line.
    property string reason
    property var channels: []
    property string actionText
    // True: the card takes a whole row of its grid and shows `rows` (a component, the instrument's channels) below its
    // header, as the card's own height decides; false: the compact card.
    property bool fullWidth: false
    property Component rows
    readonly property alias inRunTag: inRunTag
    readonly property alias actionButton: actionButton
    readonly property QtObject rowsItem: rowsLoader.item
    signal actionClicked

    implicitHeight: fullWidth ? implicitContentHeight + topPadding + bottomPadding : Theme.instrumentCardHeight
    implicitWidth: Theme.cardMinWidth
    moreAtTop: true
    accessibleTitle: name
    Accessible.description: [description, address, statusFull || statusText, statusNote, channels.join(" ")]
        .filter(s => s !== "").join(", ")
    leftPadding: Theme.space5 - Theme.space1
    rightPadding: Theme.space4
    topPadding: Theme.space4
    bottomPadding: Theme.space3 + Theme.space1 / 2

    background: Rectangle {
        radius: Theme.radiusLarge
        color: root.selected && !root.fullWidth ? Theme.accentSoft
            : root.down ? Theme.surfacePressed : root.hot ? Theme.surfaceHover : Theme.surfaceCard
        border.width: Theme.borderWidth
        border.color: root.selected || root.focusShown ? Theme.accent
            : root.hot ? Theme.dividerStrong : Theme.divider

        SelectionRing {
            visible: root.focusShown
        }
    }

    contentItem: ColumnLayout {
        // Above the card's mouse area, so that the button gets its clicks.
        z: 1
        spacing: Theme.space1 / 2

        RowLayout {
            id: headerRow

            spacing: Theme.space2
            Layout.fillWidth: true
            Layout.preferredHeight: Theme.controlHeightSmall
            // The name elides before the "more" button, which is laid over the corner.
            Layout.rightMargin: root.hasMenu ? root.moreButton.width + Theme.space2 : 0

            AppLabel {
                text: root.name
                role: "card"
                color: root.enabled ? Theme.text : Theme.textDisabled
                Layout.fillWidth: true
                Layout.maximumWidth: Math.ceil(implicitWidth)
                Layout.alignment: Qt.AlignVCenter
            }
            AppTag {
                visible: root.tag !== ""
                text: root.tag
                tone: "neutral"
                Layout.alignment: Qt.AlignVCenter
            }
            AppTag {
                id: inRunTag
                objectName: "inRunTag"
                visible: root.badge !== ""
                text: root.badge
                tone: "neutral"
                Layout.alignment: Qt.AlignVCenter
            }
            Item {
                Layout.fillWidth: true
            }
        }
        AppLabel {
            objectName: "instrumentDescription"
            text: root.fullWidth ? [root.description, root.address].filter(part => part !== "").join(" · ") : root.description
            color: root.enabled ? Theme.textMuted : Theme.textDisabled
            Layout.fillWidth: true
            Layout.preferredHeight: Theme.tagHeight
        }
        AppLabel {
            objectName: "instrumentReason"
            visible: root.fullWidth && root.reason !== ""
            text: root.reason
            color: root.enabled ? Theme.danger : Theme.textDisabled
            wrap: true
            // Three lines at most; the tooltip of the state has the whole sentence.
            maximumLineCount: 3
            elide: Text.ElideRight
            Layout.fillWidth: true
        }
        AppLabel {
            visible: !root.fullWidth
            text: root.address
            role: "detail"
            color: root.enabled ? Theme.textMuted : Theme.textDisabled
            font.features: Theme.tabularDigits
            Layout.fillWidth: true
        }
        Item {
            visible: !root.fullWidth
            Layout.fillHeight: true
        }
        RowLayout {
            id: statusRow

            visible: !root.fullWidth
            spacing: Theme.space2
            Layout.fillWidth: true
            Layout.minimumHeight: Theme.space5

            AppStateDot {
                objectName: "instrumentStatus"
                // A full-width card has its state at the right of its first line.
                parent: root.fullWidth ? headerRow : statusRow
                tooltip: false
                // Room for a reason of some length: the card is tall enough for three lines, not for four.
                maxLines: 3
                // Connecting: the logo's busy sign, larger on a full-width card.
                busySize: root.fullWidth ? Theme.icon : Theme.iconTiny
                status: root.status
                text: root.statusText
                Layout.fillWidth: !root.fullWidth
                Layout.leftMargin: -Theme.stateDotHalo
                Layout.alignment: Qt.AlignVCenter

                // A reason that does not fit is there whole: here, and in the accessible description.
                HoverHandler {
                    id: statusHover
                }
                AppToolTip {
                    objectName: "instrumentStatusTip"
                    text: [root.statusFull || root.statusText, root.statusNote].filter(part => part !== "").join("\n")
                    visible: statusHover.hovered && root.statusText !== ""
                }
            }
            Row {
                visible: root.actionText === "" && root.channels.length > 0
                spacing: Theme.space1
                Layout.alignment: Qt.AlignVCenter
                Layout.maximumWidth: root.width / 2
                Accessible.ignored: true

                Repeater {
                    model: root.channels

                    Rectangle {
                        id: chip

                        required property var modelData

                        implicitWidth: Math.max(Theme.chipMinWidth, chipText.implicitWidth + (Theme.space2 - Theme.borderWidth) * 2)
                        implicitHeight: Theme.tagHeight
                        width: Math.min(implicitWidth, root.width / (2 * 2))
                        height: implicitHeight
                        radius: Theme.radiusSmall
                        color: Theme.surfaceSunken
                        border.width: Theme.borderWidth
                        border.color: Theme.divider
                        Accessible.ignored: true

                        Text {
                            id: chipText

                            anchors.fill: parent
                            anchors.leftMargin: Theme.space2 - Theme.borderWidth
                            anchors.rightMargin: Theme.space2 - Theme.borderWidth
                            text: chip.modelData
                            color: Theme.textSecondary
                            elide: Text.ElideRight
                            horizontalAlignment: Text.AlignHCenter
                            verticalAlignment: Text.AlignVCenter
                            font.family: Theme.fontFamily
                            font.pixelSize: Theme.textCaps
                            font.weight: Theme.weightBold
                        }
                    }
                }
            }
            AppButton {
                id: actionButton
                objectName: "actionButton"
                // A full-width card has its button right of the first line, after the state.
                parent: root.fullWidth ? headerRow : statusRow
                visible: root.actionText !== ""
                text: root.actionText
                small: true
                // It keeps its text; the state text gives way (and wraps).
                Layout.minimumWidth: Math.min(implicitWidth, Math.floor(root.availableWidth / 2))
                Layout.alignment: root.fullWidth ? Qt.AlignVCenter : Qt.AlignBottom
                onClicked: root.actionClicked()
            }
        }

        Rectangle {
            visible: root.fullWidth && root.rows !== null
            color: Theme.divider
            Layout.fillWidth: true
            Layout.topMargin: Theme.space2
            Layout.preferredHeight: Theme.borderWidth
        }
        Loader {
            id: rowsLoader
            active: root.fullWidth && root.rows !== null
            visible: active
            sourceComponent: root.rows
            Layout.fillWidth: true
        }
    }
}
