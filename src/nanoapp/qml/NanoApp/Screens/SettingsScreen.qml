import QtQuick
import QtQuick.Layouts
import QtQuick.Dialogs
import NanoApp.Theme
import NanoApp.Controls
import NanoApp.Bridge

// Language, appearance and the data folder. A choice applies at once.
ScreenPage {
    id: root
    objectName: "settingsScreen"
    title: qsTr("Settings")
    mainItem: languageBox.field

    readonly property var schemes: [
        { scheme: "system", text: qsTr("Follow the system") },
        { scheme: "light", text: qsTr("Light") },
        { scheme: "dark", text: qsTr("Dark") }
    ]
    // A refusal or a failure, as a sentence.
    property string message

    // Use the folder the picker returned (a URL). A folder that is not the one in use leaves the user
    // and brings the app back to Users; the same folder changes nothing and stays here.
    function useFolder(url) {
        root.message = ""
        const before = Settings.dataFolder
        const path = Settings.pathFromUrl(url)
        if (path !== "" && Settings.setDataFolder(path) && Settings.dataFolder !== before)
            root.advance()
    }

    function useDefault() {
        root.message = ""
        const before = Settings.dataFolder
        if (Settings.resetDataFolder() && Settings.dataFolder !== before)
            root.advance()
    }

    Connections {
        target: Settings
        function onFailed(code, detail) {
            root.message = Messages.text(code, detail)
        }
    }

    Connections {
        target: Shell
        function onFailed(code, detail) {
            root.message = Messages.text(code, detail)
        }
    }

    Connections {
        target: Language
        function onFailed(code, detail) {
            root.message = Messages.text(code, detail)
        }
    }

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

        AppComboBox {
            id: languageBox
            objectName: "settingsLanguage"
            field.objectName: "settingsLanguageInput"
            label: qsTr("Language")
            model: Language.languages.map(entry => ({ value: entry.code, text: entry.name }))
            currentValue: Language.language
            onActivated: value => Language.setLanguage(value)
            Layout.fillWidth: true
        }
    }

    AppCard {
        Layout.fillWidth: true

        AppComboBox {
            objectName: "settingsAppearance"
            field.objectName: "settingsAppearanceInput"
            label: qsTr("Appearance")
            model: root.schemes.map(entry => ({ value: entry.scheme, text: entry.text }))
            currentValue: Shell.scheme
            onActivated: value => Shell.setScheme(value)
            Layout.fillWidth: true
        }
    }

    AppCard {
        Layout.fillWidth: true

        AppLabel {
            text: qsTr("Data folder")
            role: "strong"
            Layout.fillWidth: true
        }

        AppLabel {
            objectName: "dataFolderPath"
            text: Settings.dataFolder
            role: "muted"
            wrap: true
            Layout.fillWidth: true
        }

        RowLayout {
            spacing: Theme.space2
            Layout.fillWidth: true

            AppButton {
                objectName: "changeFolder"
                text: qsTr("Change…")
                iconName: "folder-open"
                onClicked: picker.open()
            }

            AppButton {
                objectName: "defaultFolder"
                text: qsTr("Use the default")
                enabled: !Settings.isDefault
                onClicked: root.useDefault()
            }

            AppButton {
                objectName: "openFolder"
                text: qsTr("Open in the file manager")
                iconName: "external-link"
                variant: "quiet"
                onClicked: Settings.openDataFolder()
            }
        }
    }

    Item {
        Layout.fillWidth: true
        Layout.fillHeight: true
    }

    FolderDialog {
        id: picker
        objectName: "folderPicker"
        title: qsTr("Choose the data folder")
        onAccepted: root.useFolder(picker.selectedFolder.toString())
    }
}
