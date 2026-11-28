import QtQuick
import QtQuick.Layouts
import NanoApp.Controls
import NanoApp.Bridge

// Placeholder: the bench comes with the next milestone. It shows who is working where, so the
// whole flow can be walked to its end.
ScreenPage {
    id: root
    objectName: "benchScreen"
    title: qsTr("Bench")
    onLeaving: Shell.leaveGroup()

    AppEmptyState {
        objectName: "benchPlaceholder"
        iconName: "flask-conical"
        title: qsTr("The bench comes next")
        text: qsTr("Instruments, channels and safety limits arrive with the next milestone.")
        Layout.fillWidth: true
        Layout.fillHeight: true

        AppCard {
            Layout.fillWidth: true
            AppLabel {
                objectName: "benchUser"
                text: qsTr("User: %1").arg(Shell.userName)
                role: "strong"
                Layout.fillWidth: true
            }
            AppLabel {
                objectName: "benchGroup"
                text: qsTr("Group: %1").arg(Shell.group)
                role: "strong"
                Layout.fillWidth: true
            }
        }
    }
}
