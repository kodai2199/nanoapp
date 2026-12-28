pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import NanoApp.Theme

// A text box with a list of suggestions: type what you like, or open the list (the chevron, Down or
// Alt+Down) and pick one. `accepted` comes on Enter or a pick; `edited` when the focus leaves changed text.
ColumnLayout {
    id: root

    property string label
    property alias text: input.text
    property alias placeholderText: input.placeholderText
    property alias field: input
    // The list of suggestions is open.
    readonly property bool listOpen: popup.opened
    // The suggestions, plain texts.
    property var suggestions: []
    // Rows the list shows before it scrolls.
    readonly property int maxRows: 6
    // Said to a screen reader after the label.
    property string description

    signal accepted
    signal edited
    // Set by whoever takes `edited`, when what was typed is refused.
    property bool refused

    spacing: Theme.space1
    implicitWidth: Math.max(Theme.space7 * 2, labelItem.implicitWidth)
    Layout.alignment: Qt.AlignTop
    Layout.fillWidth: true

    function pick(text: string): void {
        input.text = text
        popup.close()
        input.textAtFocus = text
        root.accepted()
    }

    AppLabel {
        id: labelItem

        visible: root.label !== ""
        text: root.label
        role: "detail"
        enabled: root.enabled
        Layout.fillWidth: true
    }
    TextField {
        id: input

        // The text when the field got the focus: `edited` for a different one when it leaves.
        property string textAtFocus

        implicitHeight: Theme.controlHeight
        leftPadding: Theme.space3
        rightPadding: Theme.space3 + chevron.width + Theme.space2
        topPadding: 0
        bottomPadding: 0
        font.family: Theme.fontFamily
        font.pixelSize: Theme.textBody
        font.weight: Theme.weightMedium
        color: enabled ? Theme.text : Theme.textDisabled
        placeholderTextColor: enabled ? Theme.textMuted : Theme.textDisabled
        selectionColor: Theme.accent
        selectedTextColor: Theme.accentContrast
        verticalAlignment: TextInput.AlignVCenter
        hoverEnabled: true
        selectByMouse: true
        Layout.fillWidth: true
        Layout.minimumWidth: 0
        Accessible.role: Accessible.ComboBox
        Accessible.name: root.label !== "" ? root.label : placeholderText
        Accessible.description: root.description
        onAccepted: {
            textAtFocus = text
            root.accepted()
        }
        // Leaving the field, or a way out begun while in it: false when what was typed is refused.
        function commitTyped(): bool {
            if (text === textAtFocus)
                return true
            textAtFocus = text
            root.refused = false
            root.edited()
            return !root.refused
        }
        onActiveFocusChanged: {
            if (activeFocus)
                textAtFocus = text
            else
                commitTyped()
        }
        // Down opens the list, then moves in it; Enter on a row picks it (else it accepts the text);
        // Esc closes the list and nothing more.
        Keys.onPressed: event => {
            const open = popup.opened
            if (event.key === Qt.Key_Down && !open && root.suggestions.length > 0) {
                view.currentIndex = Math.max(0, root.suggestions.indexOf(text))
                popup.open()
            } else if (event.key === Qt.Key_Down && open) {
                view.currentIndex = Math.min(view.count - 1, view.currentIndex + 1)
            } else if (event.key === Qt.Key_Up && open) {
                view.currentIndex = Math.max(0, view.currentIndex - 1)
            } else if ((event.key === Qt.Key_Return || event.key === Qt.Key_Enter) && open && view.currentIndex >= 0) {
                root.pick(root.suggestions[view.currentIndex])
            } else if (event.key === Qt.Key_Escape && open) {
                popup.close()
            } else {
                return
            }
            event.accepted = true
        }
        background: Rectangle {
            radius: Theme.radiusMedium
            color: input.enabled ? Theme.surfaceCard : Theme.surfaceSunken
            border.width: Theme.borderWidth
            border.color: !input.enabled ? Theme.divider : input.hovered ? Theme.textMuted : Theme.outline

            FocusRing {
                visible: input.activeFocus
                outside: false
                controlRadius: Theme.radiusMedium
            }
        }
        Icon {
            id: chevron

            name: "chevron-down"
            size: Theme.iconSmall
            color: input.enabled ? Theme.textMuted : Theme.textDisabled
            anchors.right: parent.right
            anchors.rightMargin: Theme.space3
            anchors.verticalCenter: parent.verticalCenter

            // The mouse's way to the list; the keyboard has Down.
            MouseArea {
                anchors.fill: parent
                anchors.margins: -Theme.space2
                enabled: input.enabled && root.suggestions.length > 0
                onClicked: popup.opened ? popup.close() : popup.open()
            }
        }

        Popup {
            id: popup

            y: input.height + Theme.space1
            implicitWidth: input.width
            implicitHeight: Math.min(view.count, root.maxRows) * Theme.menuItemHeight + topPadding + bottomPadding
            padding: Theme.space2 - Theme.space1 / 2
            focus: false
            closePolicy: Popup.CloseOnEscape | Popup.CloseOnPressOutside
            contentItem: ListView {
                id: view

                clip: true
                model: popup.opened ? root.suggestions : []
                currentIndex: -1
                delegate: Rectangle {
                    id: row

                    required property string modelData
                    required property int index

                    width: ListView.view.width
                    height: Theme.menuItemHeight
                    radius: Theme.radiusMedium
                    color: ListView.isCurrentItem || rowMouse.containsMouse ? Theme.accentSoft : Theme.clear
                    Accessible.role: Accessible.ListItem
                    Accessible.name: row.modelData

                    Text {
                        text: row.modelData
                        font.family: Theme.fontFamily
                        font.pixelSize: Theme.textBody
                        color: Theme.text
                        elide: Text.ElideRight
                        verticalAlignment: Text.AlignVCenter
                        anchors.fill: parent
                        anchors.leftMargin: Theme.space2
                        anchors.rightMargin: Theme.space2
                    }
                    MouseArea {
                        id: rowMouse

                        anchors.fill: parent
                        hoverEnabled: true
                        onClicked: root.pick(row.modelData)
                    }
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
    }
}
