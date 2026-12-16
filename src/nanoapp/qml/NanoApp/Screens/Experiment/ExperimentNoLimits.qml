import QtQuick
import NanoApp.Controls
import NanoApp.Bridge

// The warning before a channel works without limits. The seconds left come from the instruments
// (`Instruments.noLimits[channel].remaining`, -1 when no warning is open); the dialog never counts
// time: Work without limits is enabled when the instruments say 0. Accepting is never saved.
AppConfirmDialog {
    id: root
    objectName: "experimentNoLimitsDialog"

    property string channel
    readonly property int remaining: Instruments.noLimits[root.channel]?.remaining ?? -1

    function ask(channel) {
        root.channel = channel
        Instruments.warn(channel)
        root.open()
    }

    title: qsTr("Work without limits on %1?").arg(root.channel)
    message: qsTr("NanoApp will send %1 whatever voltage an experiment asks, in one jump. Set the limits on the Instruments to keep it safe.").arg(root.channel)
    cancelText: qsTr("Cancel")
    confirmText: root.remaining > 0 ? qsTr("Available in %1 s").arg(root.remaining) : qsTr("Work without limits")
    confirmWidthText: qsTr("Available in %1 s").arg(10)
    confirmEnabled: root.remaining === 0
    danger: true
    onConfirmed: Instruments.acceptNoLimits(root.channel)
    onCancelled: Instruments.cancelWarning(root.channel)
}
