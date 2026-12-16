import QtQuick
import QtQuick.Controls.Basic
import NanoApp.Theme

// A box with its label: Space ticks it, a click too. `checked` and `toggled` are the CheckBox's.
CheckBox {
    id: root
    property string label
    text: label
    spacing: Theme.space2
    padding: 0
    implicitHeight: Theme.controlHeightSmall
    implicitWidth: box.width + spacing + words.implicitWidth
    hoverEnabled: true
    focusPolicy: Qt.StrongFocus
    Accessible.name: label
    indicator: Rectangle {
        id: box
        y: (root.height - height) / 2
        width: Theme.space4 + Theme.focusWidth
        height: width
        radius: Theme.radiusSmall / 2
        color: !root.enabled ? Theme.surfaceSunken : root.checked ? Theme.accent : Theme.surfaceCard
        border.width: Theme.borderWidth
        border.color: root.checked ? Theme.accent : !root.enabled ? Theme.divider : root.hovered ? Theme.textMuted : Theme.outline
        Icon {
            anchors.centerIn: parent
            visible: root.checked
            name: "check"
            size: parent.width - Theme.space1
            color: Theme.accentContrast
        }
        FocusRing {
            visible: root.visualFocus
            controlRadius: box.radius
        }
    }
    contentItem: Text {
        id: words
        leftPadding: box.width + root.spacing
        text: root.text
        elide: Text.ElideRight
        verticalAlignment: Text.AlignVCenter
        color: root.enabled ? Theme.text : Theme.textDisabled
        font.family: Theme.fontFamily
        font.pixelSize: Theme.textBody
    }
}
