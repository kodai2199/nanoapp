pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Layouts
import QtQuick.Dialogs
import NanoApp.Theme
import NanoApp.Controls
import NanoApp.Bridge

// The Plugins page: every plugin the app finds, where it comes from and its state, and what can be
// done to it. Every refusal says why and what to do (`Messages.said`); nothing is offered while a run
// uses the plugin (the bridge refuses with `in-use`).
ColumnLayout {
    id: root

    // True while this page is the one shown: it reads the plugins again each time it is.
    property bool active: false
    // What the last action did, one sentence ("" none).
    property string notice
    // The plugin whose menu is open.
    property var menuItem: ({})

    // Do `action` after clearing the last answer.
    function run(action: var): void {
        root.notice = ""
        action()
    }

    // Use the plugin in the folder the picker returned (a URL).
    function addFolderAt(url: string): void {
        const path = Settings.pathFromUrl(url)
        if (path !== "")
            root.run(() => Plugins.addFolder(path))
    }

    function choose(entry: string, item: var): void {
        root.run(() => {
            switch (entry) {
            case "folder":
                Plugins.showFolder(item.path)
                break
            case "update":
                Plugins.update(item.path)
                break
            case "prepare":
                Plugins.prepare(item.path)
                break
            case "hide":
                Plugins.hide(item.path, true)
                break
            case "show":
                Plugins.hide(item.path, false)
                break
            case "remove":
                Plugins.remove(item.path)
                break
            case "forget":
                Plugins.forget(item.path)
                break
            }
        })
    }

    onActiveChanged: {
        root.notice = ""
        if (active)
            Plugins.refresh()
    }

    objectName: "settingsPlugins"
    spacing: Theme.space3
    Layout.fillWidth: true

    Connections {
        target: Plugins

        function onDone(action: string, detail: string): void {
            root.notice = SettingsWords.pluginDone(action, detail)
        }
    }

    RowLayout {
        spacing: Theme.space2
        Layout.fillWidth: true

        AppLabel {
            objectName: "pluginCount"
            text: qsTr("%n plugin", "", Plugins.items.length)
            role: "name"
            Layout.fillWidth: true
        }

        AppBusy {
            visible: Plugins.busy
            running: Plugins.busy
            size: Theme.iconMedium
            Accessible.name: qsTr("Working")
        }
    }

    Flow {
        spacing: Theme.space2
        Layout.fillWidth: true

        AppButton {
            objectName: "addFolder"
            text: qsTr("Add from a folder…")
            enabled: !Plugins.busy
            onClicked: picker.open()
        }

        AppButton {
            objectName: "addGit"
            text: qsTr("Add from Git…")
            enabled: !Plugins.busy
            onClicked: gitDialog.open()
        }

        AppButton {
            objectName: "browseIndex"
            text: qsTr("Browse…")
            enabled: !Plugins.busy
            onClicked: {
                root.run(() => Plugins.browse())
                indexDialog.open()
            }
        }
        AppButton {
            objectName: "checkUpdates"
            text: qsTr("Look for updates")
            enabled: !Plugins.busy
            onClicked: root.run(() => Plugins.checkUpdates())
        }
    }

    AppMessage {
        objectName: "pluginsMessage"
        visible: root.notice === "" && Messages.has(Plugins.message)
        tone: "error"
        text: SettingsWords.pluginBanner(Plugins.message, Plugins.items)
        Layout.fillWidth: true
    }

    AppMessage {
        objectName: "pluginsNotice"
        visible: root.notice !== ""
        tone: "success"
        text: root.notice
        closeLabel: qsTr("Close")
        onClosed: root.notice = ""
        Layout.fillWidth: true
    }

    AppLabel {
        objectName: "pluginsEmpty"
        visible: Plugins.items.length === 0
        text: qsTr("No plugins yet. Add one from a folder or from Git.")
        role: "detail"
        wrap: true
        Layout.fillWidth: true
    }

    ColumnLayout {
        spacing: 0
        Layout.fillWidth: true

        Repeater {
            model: Plugins.items

            AppPluginRow {
                id: row

                required property var modelData
                readonly property var stateOf: SettingsWords.state(modelData, Plugins.prepareProgress[modelData.path])

                objectName: "pluginRow"
                title: SettingsWords.pluginLabel(modelData)
                source: SettingsWords.sourceLine(modelData) + (modelData.updateTo !== "" ? " · " + qsTr("update: %1").arg(modelData.updateTo) : "")
                why: SettingsWords.stateDetail(modelData)
                note: modelData.notes.map(note => Messages.said(note)).join("\n")
                status: stateOf.status
                stateText: stateOf.text
                hidden: modelData.hidden
                hiddenText: qsTr("Hidden")
                updateText: modelData.updateTo !== "" && !modelData.hidden ? qsTr("Update") : ""
                menuLabel: qsTr("More about %1").arg(SettingsWords.pluginLabel(modelData))
                againText: modelData.again ? qsTr("Prepare again") : ""
                folderText: qsTr("Show folder")
                onUpdateRequested: root.choose("update", modelData) // lint-ok: a menu entry code, not shown
                onAgainRequested: root.choose("prepare", modelData) // lint-ok: a menu entry code, not shown
                onFolderRequested: root.choose("folder", modelData) // lint-ok: a menu entry code, not shown
                onMenuRequested: where => {
                    root.menuItem = modelData
                    pluginMenu.openAt(row, where)
                }
                onActivated: askForMenu()
            }
        }
    }

    AppMenu {
        id: pluginMenu
        objectName: "pluginMenu"
        items: SettingsWords.menuFor(root.menuItem)
        onTriggered: itemId => root.choose(itemId, root.menuItem)
    }

    SettingsIndexDialog {
        id: indexDialog
    }

    FolderDialog {
        id: picker
        title: qsTr("Choose the plugin’s folder")
        onAccepted: root.addFolderAt(picker.selectedFolder.toString())
    }

    SettingsGitDialog {
        id: gitDialog
        // Closed only once the add is accepted (its job runs); a refusal keeps what was typed and says why.
        onAdded: (url, ref) => {
            root.run(() => Plugins.addGit(url, ref))
            if (Plugins.busy)
                gitDialog.close()
            else
                gitDialog.error = Messages.said(Plugins.message)
        }
    }
}
