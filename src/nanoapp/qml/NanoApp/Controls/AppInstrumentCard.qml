pragma ComponentBehavior: Bound

import QtQuick
import QtQuick.Layouts
import NanoApp.Theme

// A card for one instrument, a delegate of AppCardGrid like AppSelectCard: name and tag on the first
// line, the description and the address, and at the bottom the state (colour and words) with the
// channels as chips, or, when `actionText` is set, a small button instead of the chips.
// `status` is one of the AppStateDot states.
RowControl {
    id: root

    property string name
    property string status: "idle"
    property string tag
    // A second, quiet tag beside the first (a card that is locked says so); empty: none.
    property string badge
    property string description
    property string address
    property string statusText
    // More about the state (what the driver needs): in the tooltip and in the accessible description.
    property string statusNote
    property var channels: []
    property string actionText
    signal actionClicked

    implicitHeight: Theme.instrumentCardHeight
    implicitWidth: Theme.cardMinWidth
    moreAtTop: true
    accessibleTitle: name
    Accessible.description: [description, address, statusText, statusNote, channels.join(" ")]
        .filter(s => s !== "").join(", ")
    leftPadding: Theme.space5 - Theme.space1
    rightPadding: Theme.space4
    topPadding: Theme.space4
    bottomPadding: Theme.space3 + Theme.space1 / 2

    background: Rectangle {
        radius: Theme.radiusLarge
        color: root.selected ? Theme.accentSoft
            : root.down ? Theme.surfacePressed : root.hot ? Theme.surfaceHover : Theme.surfaceCard
        border.width: Theme.borderWidth
        border.color: root.selected || root.focusShown ? Theme.accent
            : root.hot ? Theme.dividerStrong : Theme.divider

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

    contentItem: ColumnLayout {
        // Above the card's mouse area, so that the button gets its clicks.
        z: 1
        spacing: Theme.space1 / 2

        RowLayout {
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
            text: root.description
            color: root.enabled ? Theme.textMuted : Theme.textDisabled
            Layout.fillWidth: true
            Layout.preferredHeight: Theme.tagHeight
        }
        AppLabel {
            text: root.address
            role: "detail"
            color: root.enabled ? Theme.textMuted : Theme.textDisabled
            font.features: Theme.tabularDigits
            Layout.fillWidth: true
        }
        Item {
            Layout.fillHeight: true
        }
        RowLayout {
            spacing: Theme.space2
            Layout.fillWidth: true
            Layout.minimumHeight: Theme.space5

            AppStateDot {
                objectName: "instrumentStatus"
                tooltip: false
                status: root.status
                text: root.statusText
                Layout.fillWidth: true
                Layout.leftMargin: -Theme.stateDotHalo
                Layout.alignment: Qt.AlignVCenter

                // A reason that does not fit is there whole: here, and in the accessible description.
                HoverHandler {
                    id: statusHover
                }
                AppToolTip {
                    objectName: "instrumentStatusTip"
                    text: [root.statusText, root.statusNote].filter(part => part !== "").join("\n")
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
                objectName: "actionButton"
                visible: root.actionText !== ""
                text: root.actionText
                small: true
                // It keeps its text; the state text gives way (and wraps).
                Layout.minimumWidth: Math.min(implicitWidth, Math.floor(root.availableWidth / 2))
                Layout.alignment: Qt.AlignBottom
                onClicked: root.actionClicked()
            }
        }
    }
}
