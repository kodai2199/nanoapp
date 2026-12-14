import QtQuick
import QtQuick.Layouts
import NanoApp.Controls

// Work without limits: offered while the role has none or not all. Asking opens the warning.
AppButton {
    id: root

    // What `Bench` says of the role.
    required property var entry
    property bool locked: false

    // Work without limits asked for this role.
    signal warnRequested(string role)

    objectName: "warnButton"
    enabled: !root.locked
    visible: !Messages.has(root.entry.missing) && !root.entry.accepted
        && (root.entry.limitsState === "none" || root.entry.limitsState === "incomplete")
    text: qsTr("Work without limits…")
    tone: "warning"
    small: true
    Layout.fillWidth: false
    onClicked: root.warnRequested(root.entry.name)
}
