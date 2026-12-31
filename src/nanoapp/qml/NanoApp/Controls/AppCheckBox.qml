import QtQuick
import QtQuick.Controls.Basic
import NanoApp.Theme

// A box with its label: Space or Enter ticks it, a click too. `checked` and `toggled` are the CheckBox's.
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

    // Enter too: while a run goes, Space is the page's and pauses it. Ctrl+Enter goes on up.
    Keys.onReturnPressed: event => flipOn(event)
    Keys.onEnterPressed: event => flipOn(event)
    function flipOn(event: var): void {
        if (event.modifiers & Qt.ControlModifier)
            event.accepted = false
        else if (!event.isAutoRepeat)
            click()
    }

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
