pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Layouts
import NanoApp.Theme
import NanoApp.Controls
import NanoApp.Bridge

// Placeholder of the bench: the frame is the same, the bench itself comes with the next milestone.
Item {
    id: root
    objectName: "benchScreen"

    ColumnLayout {
        spacing: 0
        x: Math.max(Theme.space6, (root.width - width) / 2)
        y: Theme.contentPadding
        width: Math.min(root.width - Theme.space6 * 2, Theme.contentMaxWidth)
        height: root.height - Theme.contentPadding

        AppContentHeader {
            objectName: "benchHeader"
            initials: Users.users.find(user => user.folder === Shell.user)?.initials ?? ""
            crumbs: [Shell.userName, Shell.group.split("/").join(" / ")]
            title: qsTr("Bench")
            subtitle: qsTr("Instruments, channels and safety limits")
            Layout.fillWidth: true
            Layout.bottomMargin: Theme.space5
        }
        AppLabel {
            objectName: "benchText"
            text: qsTr("The bench, with its instruments, channels and safety limits, comes with the next milestone. Until then this is where it will live.")
            wrap: true
            color: Theme.textSecondary
            Layout.fillWidth: true
            Layout.maximumWidth: Theme.finderWidth
            Layout.bottomMargin: Theme.space5
        }
        AppSteps {
            objectName: "benchSteps"
            Layout.fillWidth: true
            Layout.maximumWidth: Theme.finderWidth
            steps: [
                { title: qsTr("Add yourself"), text: Shell.userName, state: "done" },
                { title: qsTr("Make an experiment group"), text: Shell.group.split("/").join(" / "), state: "done" },
                { title: qsTr("Set up the bench"), text: qsTr("Instruments, channels and safety limits."), state: "current" }
            ]
        }
        Item {
            Layout.fillWidth: true
            Layout.fillHeight: true
        }
    }
}
