import QtQuick
import QtQuick.Layouts
import QtQuick.Dialogs
import NanoApp.Theme
import NanoApp.Controls
import NanoApp.Bridge

// Language, appearance, font and the data folder, on a sheet over the frame. A choice applies at once.
AppDialog {
    id: root
    objectName: "settingsSheet"

    // A refusal or a failure, as a sentence.
    property string message
    // Another data folder is in use: the window starts again.
    signal folderChanged

    // Use the folder the picker returned (a URL); the same folder changes nothing.
    function useFolder(url) {
        root.message = ""
        const before = Settings.dataFolder
        const path = Settings.pathFromUrl(url)
        if (path !== "" && Settings.setDataFolder(path) && Settings.dataFolder !== before)
            root.folderChanged()
    }

    function useDefault() {
        root.message = ""
        const before = Settings.dataFolder
        if (Settings.resetDataFolder() && Settings.dataFolder !== before)
            root.folderChanged()
    }

    title: qsTr("Settings")
    width: parent ? Math.min(Theme.finderWidth + Theme.space7 * 2, parent.width - Theme.space6 * 2) : Theme.finderWidth
    initialFocus: languageChoice
    onAboutToShow: root.message = ""

    AppMessage {
        objectName: "settingsMessage"
        visible: root.message !== ""
        tone: "error"
        text: root.message
        closeLabel: qsTr("Close")
        onClosed: root.message = ""
        Layout.fillWidth: true
    }

    AppCard {
        Layout.fillWidth: true

        AppSettingRow {
            title: qsTr("Language")

            AppSegmented {
                id: languageChoice
                objectName: "settingsLanguage"
                label: qsTr("Language")
                currentValue: Language.language
                model: Language.languages.map(entry => ({ value: entry.code, text: entry.name }))
                onActivated: value => Language.setLanguage(value)
            }
        }
        AppSettingRow {
            title: qsTr("Appearance")
            note: qsTr("Kept for each user.")

            AppSegmented {
                objectName: "settingsAppearance"
                label: qsTr("Appearance")
                currentValue: Shell.scheme
                model: [{ value: "system", text: qsTr("System") },  // lint-ok: system are codes or formats, not shown
                        { value: "light", text: qsTr("Light") },  // lint-ok: light are codes or formats, not shown
                        { value: "dark", text: qsTr("Dark") }]  // lint-ok: dark are codes or formats, not shown
                onActivated: value => Shell.setScheme(value)
            }
        }
        AppSettingRow {
            title: qsTr("Font")
            note: qsTr("Inter looks the same on every computer.")

            AppSegmented {
                objectName: "settingsFont"
                label: qsTr("Font")
                currentValue: Shell.font
                model: [{ value: "inter", text: qsTr("Inter") }, { value: "system", text: qsTr("System") }]  // lint-ok: inter and system are codes or formats, not shown
                onActivated: value => Shell.setFont(value)
            }
        }
        AppSettingRow {
            title: qsTr("Data folder")
            note: Settings.dataFolder

            AppButton {
                objectName: "changeFolder"
                text: qsTr("Change…")
                onClicked: picker.open()
            }
            AppButton {
                objectName: "defaultFolder"
                text: qsTr("Use default")
                enabled: !Settings.isDefault
                onClicked: root.useDefault()
            }
            AppButton {
                objectName: "openFolder"
                text: qsTr("Open")
                variant: "quiet"
                onClicked: Settings.openDataFolder()
            }
        }
    }

    buttons: [
        AppButton {
            objectName: "closeSettings"
            text: qsTr("Close")
            onClicked: root.close()
        }
    ]

    FolderDialog {
        id: picker
        objectName: "folderPicker"
        title: qsTr("Choose the data folder")
        onAccepted: root.useFolder(picker.selectedFolder.toString())
    }
}
