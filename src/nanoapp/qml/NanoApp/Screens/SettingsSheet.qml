import QtQuick
import QtQuick.Layouts
import QtQuick.Dialogs
import NanoApp.Theme
import NanoApp.Controls
import NanoApp.Bridge

// Language, appearance, font, the exports and the data folder, on a sheet over the frame. A choice applies at once.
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
    initialFocus: languageChoice.field
    onAboutToShow: root.message = ""

    // Help cannot open over this sheet: F1 here opens the guide's page for Settings, when a guide ships.
    Shortcut {
        sequence: "F1"
        autoRepeat: false
        enabled: root.opened && Shell.guideFile !== ""
        onActivated: Shell.openGuide("settings")  // lint-ok: a guide page name, not shown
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

    // One hairline between rows; each row has `Theme.space3` above and below it.
    ColumnLayout {
        spacing: 0
        Layout.fillWidth: true

        AppSettingRow {
            title: qsTr("Language")
            Layout.topMargin: Theme.space3
            Layout.bottomMargin: Theme.space3
            AppComboBox {
                id: languageChoice
                objectName: "settingsLanguage"
                accessibleName: qsTr("Language")
                currentValue: Language.language
                model: Language.languages.map(entry => ({ value: entry.code, text: entry.name }))
                implicitWidth: Theme.settingChoiceWidth
                onActivated: value => Language.setLanguage(value)
            }
        }
        Rectangle {
            color: Theme.divider
            Layout.fillWidth: true
            Layout.preferredHeight: Theme.borderWidth
        }
        AppSettingRow {
            title: qsTr("Appearance")
            note: qsTr("Kept for each user.")
            Layout.topMargin: Theme.space3
            Layout.bottomMargin: Theme.space3
            AppSegmented {
                objectName: "settingsAppearance"
                label: qsTr("Appearance")
                currentValue: Shell.scheme
                model: [{ value: "system", text: qsTr("System") },  // lint-ok: system is a code or a format, not shown
                        { value: "light", text: qsTr("Light") },  // lint-ok: light is a code or a format, not shown
                        { value: "dark", text: qsTr("Dark") }]  // lint-ok: dark is a code or a format, not shown
                implicitWidth: Theme.settingChoiceWidth
                onActivated: value => Shell.setScheme(value)
            }
        }
        Rectangle {
            color: Theme.divider
            Layout.fillWidth: true
            Layout.preferredHeight: Theme.borderWidth
        }
        AppSettingRow {
            title: qsTr("Font")
            note: qsTr("Inter looks the same on every computer.")
            Layout.topMargin: Theme.space3
            Layout.bottomMargin: Theme.space3
            AppSegmented {
                objectName: "settingsFont"
                label: qsTr("Font")
                currentValue: Shell.font
                model: [{ value: "inter", text: qsTr("Inter") }, { value: "system", text: qsTr("System") }]  // lint-ok: inter and system are codes or formats, not shown
                implicitWidth: Theme.settingChoiceWidth
                onActivated: value => Shell.setFont(value)
            }
        }
        Rectangle {
            color: Theme.divider
            Layout.fillWidth: true
            Layout.preferredHeight: Theme.borderWidth
        }
        AppSettingRow {
            title: qsTr("Simulated instruments")
            note: qsTr("For training, and for trying an experiment before touching a sample. Always tagged Simulated.")
            Layout.topMargin: Theme.space3
            Layout.bottomMargin: Theme.space3
            AppSegmented {
                objectName: "settingsSimulated"
                label: qsTr("Simulated instruments")
                currentValue: Settings.showSimulated ? "on" : "off"  // lint-ok: a code or a format, not shown
                model: [{ value: "off", text: qsTr("Off") },  // lint-ok: off is a code or a format, not shown
                        { value: "on", text: qsTr("On") }]  // lint-ok: on is a code or a format, not shown
                implicitWidth: Theme.settingChoiceWidth
                onActivated: value => Settings.setShowSimulated(value === "on")
            }
        }
        Rectangle {
            color: Theme.divider
            Layout.fillWidth: true
            Layout.preferredHeight: Theme.borderWidth
        }
        AppSettingRow {
            title: qsTr("After each run also write")
            note: qsTr("Kept for each user.")
            Layout.topMargin: Theme.space3
            Layout.bottomMargin: Theme.space3
            AppSwitch {
                objectName: "settingsExportCsv"
                label: qsTr("CSV")
                checked: Settings.exportCsv
                onToggled: Settings.exportCsv = checked
            }
            AppSwitch {
                objectName: "settingsExportPng"
                label: qsTr("PNG")
                checked: Settings.exportPng
                onToggled: Settings.exportPng = checked
            }
        }
        Rectangle {
            color: Theme.divider
            Layout.fillWidth: true
            Layout.preferredHeight: Theme.borderWidth
        }
        AppSettingRow {
            title: qsTr("Queue")
            Layout.topMargin: Theme.space3
            Layout.bottomMargin: Theme.space3
            AppSwitch {
                objectName: "queueNotificationsSwitch"
                label: qsTr("Tell me when the queue holds or ends")
                checked: Settings.queueNotifications
                onToggled: Settings.setQueueNotifications(checked)
            }
        }
        Rectangle {
            color: Theme.divider
            Layout.fillWidth: true
            Layout.preferredHeight: Theme.borderWidth
        }
        ColumnLayout {
            spacing: Theme.space2
            Layout.fillWidth: true
            Layout.topMargin: Theme.space3
            Layout.bottomMargin: Theme.space3

            AppSettingRow {
                title: qsTr("Data folder")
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
                    text: qsTr("Show folder")
                    onClicked: Settings.openDataFolder()
                }
            }
            AppLabel {
                objectName: "dataFolderPath"
                text: Settings.dataFolder
                role: "detail"
                color: Theme.textMuted
                elide: Text.ElideMiddle
                Layout.fillWidth: true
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
