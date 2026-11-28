import QtQuick
import QtQuick.Layouts

// A button that shows only an icon; `label` is its accessible name and its tooltip.
AppButton {
    id: control

    required property string label

    variant: "quiet"
    Layout.fillWidth: false
    leftPadding: 0
    rightPadding: 0
    implicitWidth: implicitHeight
    Accessible.name: label

    // Why it is disabled, shown as tooltip.
    property string disabledReason

    HoverHandler {
        id: reasonHover
    }
    AppToolTip {
        text: control.enabled ? control.label : control.disabledReason
        visible: control.enabled ? control.hovered
                                 : reasonHover.hovered && control.disabledReason !== ""
    }
}
