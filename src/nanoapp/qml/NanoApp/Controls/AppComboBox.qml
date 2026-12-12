pragma ComponentBehavior: Bound

import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import NanoApp.Theme

// A choice box over a model of { value, text }. Set currentValue to select; activated(value) comes
// from the user. Looks like a field with a chevron; the list is an overlay like the menu's.
ColumnLayout {
    id: root

    property string label
    // The name a screen reader says; the label's by default (set it when the box has no visible label).
    property string accessibleName: label
    property var model: []
    property var currentValue
    property alias field: box
    readonly property alias leadText: leadItem
    readonly property alias restText: restItem
    // True: Up and Down on the closed box open the list instead of stepping to another choice (so that a
    // stray arrow never commits one): only Enter, or a click, on an item of the open list does.
    property bool arrowsOpen: false
    signal activated(var value)

    spacing: Theme.space1
    implicitWidth: Math.max(Theme.space7 * 2 * 2, labelItem.implicitWidth)

    // The two parts of a choice's text: the `lead` it names, and what follows it.
    function leadOf(index, whole) {
        const lead = index >= 0 && index < model.length ? (model[index].lead ?? "") : ""
        return lead !== "" && whole.startsWith(lead) ? lead : whole
    }

    function restOf(index, whole) {
        const lead = leadOf(index, whole)
        return lead === whole ? "" : whole.slice(lead.length)
    }

    function syncIndex() {
        const index = box.indexOfValue(currentValue)
        if (index !== box.currentIndex)
            box.currentIndex = index
    }

    onCurrentValueChanged: syncIndex()
    onModelChanged: Qt.callLater(syncIndex)
    Component.onCompleted: syncIndex()

    AppLabel {
        id: labelItem

        visible: root.label !== ""
        text: root.label
        role: "strong"
        enabled: root.enabled
        Layout.fillWidth: true
    }

    ComboBox {
        id: box

        // How many rows the open list shows before it scrolls.
        readonly property int maxRows: 6

        model: root.model
        textRole: "text"
        valueRole: "value"
        implicitHeight: Theme.controlHeight
        leftPadding: Theme.space3
        rightPadding: Theme.space3
        topPadding: 0
        bottomPadding: 0
        hoverEnabled: true
        focusPolicy: Qt.StrongFocus
        font.family: Theme.fontFamily
        font.pixelSize: Theme.textBody
        font.weight: Theme.weightMedium
        Layout.fillWidth: true
        Layout.minimumWidth: 0
        Accessible.role: Accessible.ComboBox
        Accessible.name: root.accessibleName !== "" ? root.accessibleName : displayText
        Accessible.description: displayText

        // The owner's `currentValue` binding drives what shows (not assigned here, that
        // would cut it): a value the owner takes arrives through it, one it refuses or
        // reverts goes back to what it holds.
        onActivated: index => {
            root.activated(valueAt(index))
            Qt.callLater(root.syncIndex)
        }

        // Alt+Down opens the list (so do Up and Down, with `arrowsOpen`).
        Keys.priority: Keys.BeforeItem
        Keys.onPressed: event => {
            if (event.key === Qt.Key_Down && (event.modifiers & Qt.AltModifier)) {
                if (!popup.visible)
                    popup.open()
                event.accepted = true
            } else if (root.arrowsOpen && !popup.visible && (event.key === Qt.Key_Up || event.key === Qt.Key_Down)) {
                popup.open()
                event.accepted = true
            }
        }
        // Enter opens the list. On release: the box's own release handling would close it again.
        Keys.onReleased: event => {
            if ((event.key === Qt.Key_Return || event.key === Qt.Key_Enter) && !popup.visible) {
                popup.open()
                event.accepted = true
            }
        }

        // A choice with a `lead` (the start of its text) elides in the middle of the lead and keeps the
        // rest whole: "smu1 · channel a" with a long name is "nnnn…nnnn · channel a", never a cut "channel".
        contentItem: RowLayout {
            spacing: 0

            Text {
                id: leadItem
                objectName: "choiceLead"
                text: root.leadOf(box.currentIndex, box.displayText)
                font: box.font
                color: box.enabled ? Theme.text : Theme.textDisabled
                elide: root.restOf(box.currentIndex, box.displayText) !== "" ? Text.ElideMiddle : Text.ElideRight
                verticalAlignment: Text.AlignVCenter
                Layout.fillWidth: true
                Layout.minimumWidth: 0
                Layout.maximumWidth: Math.ceil(implicitWidth)
            }
            Text {
                id: restItem
                objectName: "choiceRest"
                visible: text !== ""
                text: root.restOf(box.currentIndex, box.displayText)
                font: box.font
                color: box.enabled ? Theme.text : Theme.textDisabled
                verticalAlignment: Text.AlignVCenter
                Layout.fillWidth: false
            }
            Item {
                Layout.fillWidth: true
                Layout.preferredWidth: 0
                Layout.minimumWidth: box.indicator.width + Theme.space2
            }
        }

        indicator: Icon {
            x: box.width - width - Theme.space3
            y: (box.height - height) / 2
            name: "chevron-down"
            size: Theme.iconSmall
            color: box.enabled ? Theme.textMuted : Theme.textDisabled
        }

        background: Rectangle {
            radius: Theme.radiusMedium
            color: !box.enabled ? Theme.surfaceSunken
                : box.down ? Theme.surfaceSelected
                : box.hovered ? Theme.surfaceHover : Theme.surfaceCard
            border.width: Theme.borderWidth
            border.color: !box.enabled ? Theme.divider : box.hovered ? Theme.textMuted : Theme.outline
        }

        delegate: ItemDelegate {
            id: item

            required property var model
            required property int index
            readonly property bool current: box.currentIndex === item.index

            width: ListView.view ? ListView.view.width : implicitWidth
            height: Theme.menuItemHeight
            leftPadding: Theme.space3 - Theme.space1 / 2
            rightPadding: Theme.space3 - Theme.space1 / 2
            topPadding: 0
            bottomPadding: 0
            highlighted: box.highlightedIndex === item.index
            hoverEnabled: true
            Accessible.name: item.model[box.textRole]

            contentItem: RowLayout {
                spacing: Theme.space2

                Text {
                    text: item.model[box.textRole]
                    font: box.font
                    color: Theme.text
                    elide: Text.ElideRight
                    verticalAlignment: Text.AlignVCenter
                    Layout.fillWidth: true
                    Layout.minimumWidth: 0
                    Layout.alignment: Qt.AlignVCenter
                }
                Icon {
                    visible: item.current
                    name: "check"
                    size: Theme.iconSmall
                    color: Theme.accent
                    Layout.alignment: Qt.AlignVCenter
                }
            }

            background: Rectangle {
                radius: Theme.radiusMedium
                color: item.highlighted ? Theme.accentSoft
                    : item.current ? Theme.surfaceSelected : Theme.clear
            }
        }

        popup: Popup {
            id: list

            // Set when it opens: below the box if the list fits there, else above it, else on the side
            // with more room, cut to it. It never leaves the window.
            property bool above: false
            property real room: Theme.menuItemHeight * box.maxRows

            y: above ? -height - Theme.space1 : box.height + Theme.space1
            width: box.width
            height: Math.min(Math.min(box.count, box.maxRows) * Theme.menuItemHeight + topPadding + bottomPadding,
                             room)
            padding: Theme.space2 - Theme.space1 / 2

            onAboutToShow: {
                const top = box.mapToItem(null, 0, 0).y
                const below = Overlay.overlay.height - top - box.height - Theme.space1 - Theme.space2
                const over = top - Theme.space1 - Theme.space2
                const wanted = Math.min(box.count, box.maxRows) * Theme.menuItemHeight
                    + topPadding + bottomPadding
                above = wanted > below && over > below
                room = above ? over : below
            }

            contentItem: ListView {
                clip: true
                implicitHeight: contentHeight
                model: box.popup.visible ? box.delegateModel : null
                currentIndex: box.highlightedIndex
                ScrollBar.vertical: AppScrollBar {
                }
            }

            background: Rectangle {
                radius: Theme.radiusMedium + Theme.space1 / 2
                color: Theme.surfaceOverlay
                border.width: Theme.borderWidth
                border.color: Theme.dividerStrong

                AppShadow {
                    radius: parent.radius
                }
            }
        }

        FocusRing {
            visible: box.visualFocus
        }
    }
}
