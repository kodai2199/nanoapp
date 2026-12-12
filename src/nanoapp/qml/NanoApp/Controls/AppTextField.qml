import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import NanoApp.Theme

// A text field with its label above and its error below.
ColumnLayout {
    id: root

    property string label
    property alias placeholderText: input.placeholderText
    property alias text: input.text
    property string errorText
    property string iconName
    property alias readOnly: input.readOnly
    property alias echoMode: input.echoMode
    property alias field: input
    readonly property alias errorLine: errorLabel
    // Items placed here are drawn at the right end of the field (the search field puts its clear button there).
    property alias trailing: trailingSlot.data
    signal accepted

    spacing: Theme.space1
    implicitWidth: Math.max(Theme.space7 * 2 * 2, label.implicitWidth)

    AppLabel {
        id: label

        visible: root.label !== ""
        text: root.label
        role: "strong"
        enabled: root.enabled
        Layout.fillWidth: true
    }

    TextField {
        id: input

        implicitHeight: Theme.controlHeight
        leftPadding: Theme.space3 + (root.iconName !== "" ? Theme.iconSmall + Theme.space2 : 0)
        rightPadding: Theme.space3 + trailingSlot.width
        topPadding: 0
        bottomPadding: 0
        font.family: Theme.fontFamily
        font.pixelSize: Theme.textBody
        color: enabled ? Theme.text : Theme.textDisabled
        placeholderTextColor: enabled ? Theme.textMuted : Theme.textDisabled
        selectionColor: Theme.accent
        selectedTextColor: Theme.accentContrast
        verticalAlignment: TextInput.AlignVCenter
        hoverEnabled: true
        selectByMouse: true
        Layout.fillWidth: true
        Accessible.role: Accessible.EditableText
        Accessible.name: root.label !== "" ? root.label : placeholderText
        Accessible.description: root.errorText
        onAccepted: root.accepted()

        background: Rectangle {
            radius: Theme.radiusMedium
            color: input.enabled ? Theme.surfaceCard : Theme.surfaceSunken
            border.width: root.errorText !== "" ? Theme.focusWidth : Theme.borderWidth
            border.color: root.errorText !== "" ? Theme.danger
                : !input.enabled ? Theme.divider
                : input.hovered ? Theme.textMuted : Theme.outline

            Icon {
                visible: root.iconName !== ""
                name: root.iconName
                size: Theme.iconSmall
                color: input.enabled ? Theme.textMuted : Theme.textDisabled
                x: Theme.space3
                anchors.verticalCenter: parent.verticalCenter
            }
            FocusRing {
                visible: input.activeFocus
                outside: false
                controlRadius: Theme.radiusMedium
            }
        }

        // Above the text, so that a button in it gets the clicks.
        Row {
            id: trailingSlot

            z: 1
            anchors.right: parent.right
            anchors.rightMargin: Theme.space1
            anchors.verticalCenter: parent.verticalCenter
        }
    }

    AppLabel {
        id: errorLabel

        objectName: "errorLine"
        visible: root.errorText !== ""
        text: root.errorText
        role: "small"
        color: Theme.danger
        wrap: true
        Layout.fillWidth: true
    }
}
