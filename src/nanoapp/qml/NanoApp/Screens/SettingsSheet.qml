import QtQuick
import QtQuick.Layouts
import QtQuick.Dialogs
import NanoApp.Theme
import NanoApp.Controls
import NanoApp.Bridge

// Settings in sections, one page shown: General (language, appearance, font, exports), Data folder, Plugins,
// Doctor and Updates, on a sheet over the frame. A choice applies at once.
AppDialog {
    id: root
    objectName: "settingsSheet"

    readonly property alias general: general

    // A refusal or a failure of the data folder, as a sentence.
    property string message
    // The page shown: "general", "data", "plugins", "doctor" or "updates".
    property string section: "general" // lint-ok: a section code, not shown
    // Another data folder is in use: the window starts again.
    signal folderChanged

    // Use the folder the picker returned (a URL); the same folder changes nothing.
    function useFolder(url) {
        root.message = ""
        const before = Settings.snapshot.dataFolder
        const picked = Settings.act("pathFromUrl", {url})
        if (picked.ok && Settings.act("setDataFolder", {path: picked.detail.path}).ok
                && Settings.snapshot.dataFolder !== before)
            root.folderChanged()
    }

    function useDefault() {
        root.message = ""
        const before = Settings.snapshot.dataFolder
        if (Settings.act("resetDataFolder", {}).ok && Settings.snapshot.dataFolder !== before)
            root.folderChanged()
    }

    title: qsTr("Settings")
    width: parent ? Math.min(Theme.finderWidth + Theme.space7 * 2, parent.width - Theme.space6 * 2) : Theme.finderWidth
    initialFocus: general.firstFocus
    onAboutToShow: {
        root.message = ""
        root.section = "general" // lint-ok: a section code, not shown
    }
    onSectionChanged: root.message = ""

    // Help cannot open over this sheet: F1 here opens the guide's page for Settings, when a guide ships.
    AppActions {
        enabled: root.opened
        actions: [{ id: "guide", key: "F1", silent: true, global: true, enabled: Shell.snapshot.guideFile !== "", run: () => Shell.act("openGuide", {page: "settings"}) }] // lint-ok: a guide page name, not shown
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

    AppSegmented {
        id: sections
        objectName: "settingsSections"
        label: qsTr("Sections")
        currentValue: root.section
        model: [{ value: "general", text: qsTr("General") }, // lint-ok: general, a section code, not shown
            { value: "data", text: qsTr("Data folder") }, // lint-ok: data, a section code, not shown
            { value: "plugins", text: qsTr("Plugins") }, // lint-ok: plugins, a section code, not shown
            { value: "doctor", text: qsTr("Doctor") }, // lint-ok: doctor, a section code, not shown
            { value: "updates", text: qsTr("Updates") }] // lint-ok: updates, a section code, not shown
        onActivated: value => root.section = value
        Layout.fillWidth: true
    }

    // One page shown; the others stay made (so they keep their state) and out of the layout.
    SettingsGeneral {
        id: general
        visible: root.section === "general"
    }

    SettingsData {
        visible: root.section === "data"
        onChange: picker.open()
        onUseDefault: root.useDefault()
    }

    SettingsPlugins {
        visible: root.section === "plugins"
        active: root.opened && root.section === "plugins"
    }

    SettingsDoctor {
        visible: root.section === "doctor"
        active: root.opened && root.section === "doctor"
    }

    SettingsUpdates {
        visible: root.section === "updates"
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
        title: qsTr("Choose the data folder")
        onAccepted: root.useFolder(picker.selectedFolder.toString())
    }
}
