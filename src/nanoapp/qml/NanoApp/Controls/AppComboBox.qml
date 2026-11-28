pragma ComponentBehavior: Bound

import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import NanoApp.Theme

// A choice box over a model of { value, text }. Set currentValue to select; activated(value) comes
// from the user.
ColumnLayout {
    id: root

    property string label
    property var model: []
    property var currentValue
    property alias field: box
    signal activated(var value)

    spacing: Theme.space1
    implicitWidth: Math.max(Theme.space7 * 2 * 2, labelItem.implicitWidth)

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
        Layout.fillWidth: true
        Accessible.role: Accessible.ComboBox
        Accessible.name: root.label !== "" ? root.label : displayText
        Accessible.description: displayText

        onActivated: index => {
            root.currentValue = valueAt(index)
            root.activated(root.currentValue)
        }
        // Enter opens the list. On release: the box's own release handling would close it again.
        Keys.onReleased: event => {
            if ((event.key === Qt.Key_Return || event.key === Qt.Key_Enter) && !popup.visible) {
                popup.open()
                event.accepted = true
            }
        }

        contentItem: Text {
            text: box.displayText
            font: box.font
            color: box.enabled ? Theme.text : Theme.textDisabled
            elide: Text.ElideRight
            verticalAlignment: Text.AlignVCenter
            rightPadding: box.indicator.width + Theme.space2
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
                : box.hovered ? Theme.surfaceHover : Theme.surfaceRaised
            border.width: Theme.borderWidth
            border.color: box.enabled ? Theme.outline : Theme.divider
        }

        delegate: ItemDelegate {
            id: item

            required property var model
            required property int index

            width: ListView.view ? ListView.view.width : implicitWidth
            height: Theme.controlHeight
            leftPadding: Theme.space3
            rightPadding: Theme.space3
            topPadding: 0
            bottomPadding: 0
            highlighted: box.highlightedIndex === item.index
            hoverEnabled: true
            Accessible.name: item.model[box.textRole]

            contentItem: Text {
                text: item.model[box.textRole]
                font: box.font
                color: Theme.text
                elide: Text.ElideRight
                verticalAlignment: Text.AlignVCenter
            }
            background: Rectangle {
                color: item.highlighted ? Theme.surfaceHover
                    : box.currentIndex === item.index ? Theme.surfaceSelected : Theme.surfaceRaised
            }
        }

        popup: Popup {
            y: box.height + Theme.space1
            width: box.width
            height: Math.min(contentItem.implicitHeight + topPadding + bottomPadding,
                             Theme.controlHeight * box.maxRows + topPadding + bottomPadding)
            padding: Theme.borderWidth

            contentItem: ListView {
                clip: true
                implicitHeight: contentHeight
                model: box.popup.visible ? box.delegateModel : null
                currentIndex: box.highlightedIndex
                ScrollBar.vertical: AppScrollBar {
                }
            }
            background: Rectangle {
                radius: Theme.radiusMedium
                color: Theme.surfaceRaised
                border.width: Theme.borderWidth
                border.color: Theme.outline
            }
        }

        FocusRing {
            visible: box.visualFocus
        }
    }
}
