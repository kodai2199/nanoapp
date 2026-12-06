import QtQuick
import NanoApp.Controls
import NanoApp.Bridge

// The warning before a role works without limits. The seconds left come from the bridge (`remaining`, -1 when
// no warning is open); the dialog never counts time: Confirm is enabled when the bridge says 0.
AppConfirmDialog {
    id: root
    objectName: "noLimitsDialog"

    property string role
    property string channel
    property int remaining: -1
    property string error
    // "Set limits": the screen puts the focus in the first limit field of the role.
    signal setLimits(string role)

    readonly property string roleText: BenchWords.roleNameOf(Bench.roles, role)

    title: qsTr("Work without limits on %1?").arg(roleText)
    message: error !== "" ? error
        : channel !== "" ? qsTr("NanoApp will send %1 whatever voltage an experiment asks, in one jump. Channel: %2.").arg(roleText).arg(channel)
        : qsTr("NanoApp will send %1 whatever voltage an experiment asks, in one jump.").arg(roleText)
    cancelText: qsTr("Cancel")
    alternateText: qsTr("Set limits")
    confirmText: remaining > 0 ? qsTr("Available in %1 s").arg(remaining) : qsTr("Work without limits")
    confirmWidthText: qsTr("Available in %1 s").arg(10)
    confirmEnabled: remaining === 0
    danger: true
    onConfirmed: Bench.acceptNoLimits(role)
    onCancelled: Bench.cancelWarning(role)
    onAlternate: {
        Bench.cancelWarning(role)
        root.setLimits(role)
    }
}
