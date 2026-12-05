import QtQuick
import QtQuick.Layouts
import NanoApp.Theme
import NanoApp.Controls
import NanoApp.Bridge

// The Updates page: which version this is, whether a newer one is out, and how to get it: the app
// updates itself (`self`), the release page is opened (`page`), or a command is run (`command`).
ColumnLayout {
    id: root

    readonly property bool out: (Updates.available.version ?? "") !== ""

    objectName: "settingsUpdates"
    spacing: Theme.space3
    Layout.fillWidth: true

    AppLabel {
        objectName: "updatesVersion"
        text: qsTr("NanoApp %1").arg(Shell.version)
        role: "name"
        Layout.fillWidth: true
    }

    AppSettingRow {
        title: qsTr("New versions")
        note: qsTr("NanoApp asks GitHub once a day, and says nothing when it cannot. Nothing is installed without your click.")
        Layout.topMargin: Theme.space3
        Layout.bottomMargin: Theme.space3

        AppSwitch {
            objectName: "updatesEnabled"
            label: qsTr("Look for a new version once a day")
            checked: Updates.enabled
            onToggled: Updates.setEnabled(checked)
        }
    }

    AppStateDot {
        objectName: "updatesState"
        status: Updates.checking ? "busy" : root.out ? "accent" : Updates.enabled ? "ok" : "idle"
        text: Updates.checking ? qsTr("Looking for a new version…")
            : root.out ? qsTr("NanoApp %1 is out. You have %2.").arg(Updates.available.version).arg(Shell.version)
            : Updates.enabled ? qsTr("NanoApp is up to date.") : qsTr("Not looking for a new version.")
        Layout.fillWidth: true
    }

    AppMessage {
        objectName: "updatesMessage"
        visible: (Updates.message.code ?? "") !== ""
        tone: "error"
        text: SettingsWords.updateMessage(Updates.message)
        Layout.fillWidth: true
    }

    RowLayout {
        spacing: Theme.space2
        visible: root.out && Updates.how === "self"
        Layout.fillWidth: true

        AppButton {
            objectName: "updateNow"
            text: qsTr("Update to %1").arg(Updates.available.version ?? "")
            variant: "accent"
            enabled: Updates.canUpdate
            onClicked: Updates.update()
        }

        AppBusy {
            objectName: "updatesBusy"
            visible: Updates.busy
            running: Updates.busy
            size: Theme.iconMedium
            Accessible.name: qsTr("Getting ready")
        }
    }

    AppButton {
        objectName: "settingsUpdatePage"
        visible: root.out && Updates.how === "page"
        text: qsTr("Open the release page")
        variant: "accent"
        onClicked: Updates.openPage()
    }

    ColumnLayout {
        spacing: Theme.space2
        visible: root.out && Updates.how === "command"
        Layout.fillWidth: true

        AppLabel {
            text: qsTr("Update NanoApp with this command:")
            role: "detail"
            wrap: true
            Layout.fillWidth: true
        }

        AppTextField {
            objectName: "settingsUpdateCommand"
            label: qsTr("Command")
            text: Updates.command
            readOnly: true
            field.selectByMouse: true
            Layout.fillWidth: true
        }
    }
}
