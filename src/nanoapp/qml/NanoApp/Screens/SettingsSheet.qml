import QtQuick
import QtQuick.Layouts
import QtQuick.Dialogs
import NanoApp.Theme
import NanoApp.Controls
import NanoApp.Bridge

// Settings in sections, one page shown: General (language, appearance, font, exports), Data folder, Plugins,
// Health, on a sheet over the frame. A choice applies at once.
AppDialog {
    id: root
    objectName: "settingsSheet"

    readonly property alias general: general

    // A refusal or a failure of the data folder, as a sentence.
    property string message
    // The message that the waiting runs refused something: it offers the queue.
    property string queueMessage
    property bool toQueue: false
    // The page shown: "general", "data", "plugins" or "health".
    property string section: "general" // lint-ok: a section code, not shown
    // "New plugin…" was asked from elsewhere: its dialog opens once the sheet has.
    property bool toNewPlugin: false
    property bool toExperiments: false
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

    // A refusal of the switch or of a row's Refresh; it goes when its cause does.
    function refuse(action: string, problem: var): void {
        root.message = Messages.said(problem)
        root.queueMessage = problem.code === "runs-waiting" ? root.message : ""
        lateRefusal.show(action, problem)
    }

    function openNewPlugin(): void {
        root.toNewPlugin = true
        root.open()
        root.section = "plugins" // lint-ok: a section code, not shown
    }

    title: qsTr("Settings")
    width: parent ? Math.min(Theme.finderWidth + Theme.space7 * 2, parent.width - Theme.space6 * 2) : Theme.finderWidth
    initialFocus: root.section === "plugins" ? plugins.newButton : general.firstFocus
    onOpened: {
        if (root.toNewPlugin)
            plugins.newPlugin()
        root.toNewPlugin = false
    }
    onAboutToShow: {
        root.message = ""
        root.section = "general" // lint-ok: a section code, not shown
    }
    onSectionChanged: root.message = ""
    // a refusal asked from far down the page is brought into view
    onMessageChanged: if (root.message !== "")
        Qt.callLater(root.reveal, banner)
    onClosed: {
        if (root.toQueue)
            Navigator.open("queue", {}) // lint-ok: a name, not shown
        root.toQueue = false
        if (root.toExperiments)
            Navigator.chooseSection("experiments") // lint-ok: a name, not shown
        root.toExperiments = false
    }

    // Help cannot open over this sheet: F1 here opens the guide's page for Settings, when a guide ships.
    readonly property AppActions guideKeys: AppActions {
        enabled: root.opened
        actions: [{ id: "guide", key: "F1", silent: true, global: true, enabled: Shell.guideFile !== "", run: () => Shell.openGuide("settings") }] // lint-ok: a guide page name, not shown
    }

    InstrumentsRefusal {
        id: lateRefusal
        onShownChanged: if (!shown && root.message === Messages.said(problem))
            root.message = ""
    }

    AppMessage {
        id: banner
        objectName: "settingsMessage"
        visible: root.message !== ""
        tone: "error"
        text: root.message
        actionLabel: root.message === root.queueMessage ? qsTr("Open the queue") : ""
        // the queue opens once this sheet has gone
        onAction: {
            root.toQueue = true
            root.close()
        }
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
            { value: "health", text: qsTr("Health") }] // lint-ok: health, a section code, not shown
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
        id: plugins
        onRefreshAsked: root.message = ""
        onRevealAsked: item => root.reveal(item)
        onExperimentsAsked: {
            root.toExperiments = true
            root.close()
        }
        visible: root.section === "plugins"
        active: root.opened && root.section === "plugins"
    }

    SettingsHealth {
        visible: root.section === "health"
        active: root.opened && root.section === "health"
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
