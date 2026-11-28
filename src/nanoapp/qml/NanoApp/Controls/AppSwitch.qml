import QtQuick
import QtQuick.Controls.Basic
import NanoApp.Theme

Switch {
    id: control

    implicitHeight: Theme.controlHeight
    implicitWidth: implicitContentWidth + leftPadding + rightPadding
    padding: 0
    spacing: Theme.space3
    hoverEnabled: true
    focusPolicy: Qt.StrongFocus
    font.family: Theme.fontFamily
    font.pixelSize: Theme.textBody
    Accessible.role: Accessible.CheckBox
    Accessible.name: text

    Keys.onReturnPressed: if (enabled) click()
    Keys.onEnterPressed: if (enabled) click()

    indicator: Rectangle {
        readonly property real margin: (height - handle.height) / 2

        x: control.leftPadding
        y: (control.height - height) / 2
        implicitWidth: Theme.space7
        implicitHeight: Theme.icon + Theme.space1
        radius: Theme.radiusFull
        color: !control.enabled ? Theme.surfaceSunken
            : control.checked ? Theme.accent : Theme.surfaceRaised
        border.width: Theme.borderWidth
        border.color: !control.enabled ? Theme.divider
            : control.checked ? Theme.accent : Theme.outline

        Rectangle {
            id: handle

            x: control.checked ? parent.width - width - parent.margin : parent.margin
            y: parent.margin
            width: Theme.icon
            height: width
            radius: Theme.radiusFull
            color: !control.enabled ? Theme.textDisabled
                : control.checked ? Theme.accentContrast : Theme.textMuted
            Behavior on x {
                NumberAnimation {
                    duration: Theme.durationFast
                }
            }
        }
    }

    contentItem: Text {
        leftPadding: control.indicator.width + control.spacing
        text: control.text
        font: control.font
        color: control.enabled ? Theme.text : Theme.textDisabled
        elide: Text.ElideRight
        verticalAlignment: Text.AlignVCenter
    }

    FocusRing {
        visible: control.visualFocus
        controlRadius: Theme.radiusMedium
    }
}
