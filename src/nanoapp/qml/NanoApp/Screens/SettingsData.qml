import QtQuick
import QtQuick.Layouts
import NanoApp.Theme
import NanoApp.Controls
import NanoApp.Bridge

// The data folder: where it is, and how to change it. The sheet owns the folder picker and the
// refusal message (`change` and `useDefault` ask it).
ColumnLayout {
    id: root

    signal change
    signal useDefault

    objectName: "settingsData"
    spacing: Theme.space2
    Layout.fillWidth: true
    Layout.topMargin: Theme.space3
    Layout.bottomMargin: Theme.space3

    AppSettingRow {
        title: qsTr("Data folder")

        AppButton {
            objectName: "changeFolder"
            text: qsTr("Change…")
            onClicked: root.change()
        }

        AppButton {
            objectName: "defaultFolder"
            text: qsTr("Use default")
            enabled: !Settings.snapshot.isDefault
            onClicked: root.useDefault()
        }

        AppButton {
            objectName: "openFolder"
            text: qsTr("Show folder")
            onClicked: Settings.act("openDataFolder", {})
        }
    }

    AppLabel {
        objectName: "dataFolderPath"
        text: Settings.snapshot.dataFolder
        role: "detail"
        color: Theme.textMuted
        elide: Text.ElideMiddle
        Layout.fillWidth: true
    }
}
