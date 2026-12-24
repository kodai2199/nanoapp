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
    // The plugin just made by "New plugin…": `{name, path, driver}`, null when none.
    property var made: null
    // The plugin asked about removing, and whether the removed one was a link.
    property var removing: ({})
    // The row that keeps the focus while the list is made anew: its plugin, and its place.
    property string heldPath
    property int heldIndex: 0
    // The button that opens "New plugin…", the sheet's first stop on this page.
    readonly property alias newButton: newButton

    // The instruments are asked to open again, and the queue's refusal is to be said anew.
    signal refreshAsked
    // "Experiments" was pressed on the message of a new plugin.
    signal experimentsAsked
    // `item` is to be brought into sight.
    signal revealAsked(var item)

    function newPlugin(): void {
        root.made = null
        root.notice = ""
        newDialog.active = true;
        (newDialog.item as SettingsNewPluginDialog).open()
    }

    function holdsFocus(item: var): bool {
        return Tree.holds(item, root.Window.activeFocusItem)
    }

    // The row asked about is held from the question on: the list may be made anew under it.
    function askRemove(path: string): void {
        root.heldIndex = Plugins.items.findIndex(p => p.path === path)
        root.heldPath = path
        removeDialog.active = true;
        (removeDialog.item as AppConfirmDialog).open()
    }

    // The focus on the held plugin's row; gone, on the row in its place; none left, on "New plugin…".
    function restorePlace(): void {
        if (!root.visible)
            return
        const found = Plugins.items.findIndex(p => p.path === root.heldPath)
        const item = repeater.itemAt(found >= 0 ? found : Math.min(root.heldIndex, repeater.count - 1)) ?? newButton
        item.forceActiveFocus(Qt.TabFocusReason)
    }

    // Do `action` after clearing the last answer.
    function run(action: var): void {
        root.notice = ""
        root.made = null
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
                root.removing = item
                root.askRemove(item.path)
                break
            case "forget":
                Plugins.forget(item.path)
                break
            }
        })
    }

    onActiveChanged: {
        root.notice = ""
        root.made = null
        if (active)
            Plugins.refresh()
    }

    objectName: "settingsPlugins"
    spacing: Theme.space3
    Layout.fillWidth: true

    Connections {
        target: Plugins

        function onDone(action: string, detail: string): void {
            // "Show folder" changes nothing: what was said stays
            if (action === "showFolder" || action === "create")
                return
            root.notice = action === "remove" && root.removing.link ? qsTr("Removed. The folder it leads to was not touched.")
                : SettingsWords.pluginDone(action, detail)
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
            id: newButton
            objectName: "newPlugin"
            text: qsTr("New plugin…")
            variant: "accent"
            onClicked: root.newPlugin()
        }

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
        id: pluginsMessage
        objectName: "pluginsMessage"
        onVisibleChanged: if (visible)
            Qt.callLater(root.revealAsked, this)
        // a failure of "New plugin…" is said in its dialog
        visible: root.notice === "" && Messages.has(Plugins.message) && Plugins.message.action !== "create"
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

    AppMessage {
        objectName: "pluginMade"
        visible: root.made !== null
        tone: "success"
        text: root.made === null ? ""
            : qsTr("Created “%1”. Open its folder to edit it, then reopen NanoApp to use the changes.").arg(root.made.name)
                + (root.made.driver && !Settings.showSimulated ? " " + qsTr("It is listed with the simulated instruments.") : "")
        closeLabel: qsTr("Close")
        onClosed: {
            root.made = null
            newButton.forceActiveFocus(Qt.TabFocusReason)
        }
        Layout.fillWidth: true
    }

    Flow {
        visible: root.made !== null
        spacing: Theme.space2
        Layout.fillWidth: true

        AppButton {
            id: madeFolder
            objectName: "madeFolder"
            text: qsTr("Show folder")
            small: true
            onClicked: Plugins.showFolder(root.made.path)
        }

        AppButton {
            objectName: "madeExperiments"
            visible: Navigator.inProject
            text: qsTr("Experiments")
            small: true
            onClicked: root.experimentsAsked()
        }

        AppButton {
            objectName: "madeShowSimulated"
            visible: root.made !== null && root.made.driver && !Settings.showSimulated
            text: qsTr("Show simulated instruments")
            small: true
            onClicked: {
                Settings.setShowSimulated(true)
                if (Settings.showSimulated) // this one goes; refused, it stays and keeps the focus
                    madeFolder.forceActiveFocus(Qt.TabFocusReason)
            }
        }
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
            id: repeater
            model: Plugins.items

            onItemRemoved: (index, item) => {
                if (!root.holdsFocus(item))
                    return
                root.heldPath = (item as AppPluginRow).path
                root.heldIndex = index
                Qt.callLater(root.restorePlace)
            }

            AppPluginRow {
                id: row

                required property var modelData
                path: modelData.path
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
                folderText: modelData.author || modelData.again ? qsTr("Show folder") : ""
                waitText: modelData.needsRefresh ? qsTr("New; refresh the instruments to list it") : ""
                refreshText: qsTr("Refresh")
                refreshEnabled: !Instruments.opening && !Instruments.closing && !Instruments.zeroing && !Instruments.stuck
                copyValue: modelData.problem.code === "sdk-old" ? modelData.problem.facts.lines : ""
                onRefreshRequested: {
                    root.refreshAsked()
                    Instruments.reload()
                }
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

    // The two dialogs of this page's plugins are made when first asked for: made with the sheet, their
    // window bindings crash Qt 6 while another popup opens (M10, review of part L).
    Loader {
        id: newDialog
        active: false
        visible: false
        sourceComponent: SettingsNewPluginDialog {
            onCreated: (path, name, driver) => {
                root.made = { name: name, path: path, driver: driver }
                root.heldPath = path
            }
            // after the dialog gave the focus back to what opened it
            onClosed: if (root.made !== null)
                root.restorePlace()
        }
    }

    Loader {
        id: removeDialog
        active: false
        visible: false
        sourceComponent: AppConfirmDialog {
            objectName: "removePluginDialog"
            title: qsTr("Remove plugin")
            message: {
                if (root.removing.path === undefined)
                    return ""
                const name = SettingsWords.pluginLabel(root.removing)
                return root.removing.link
                    ? qsTr("Remove “%1”? Its link in your plugins folder goes. The folder it leads to, with your code, stays.").arg(name)
                    : qsTr("Remove “%1”? Its folder, with your code, goes to the trash.").arg(name)
            }
            cancelText: qsTr("Cancel")
            confirmText: qsTr("Remove")
            danger: true
            onConfirmed: root.run(() => Plugins.remove(root.removing.path))
            // after the dialog gave the focus back to what opened it, if that is still there
            onClosed: {
                const row = repeater.itemAt(root.heldIndex)
                if (row === null || !root.holdsFocus(row))
                    root.restorePlace()
                // a refusal said at the top of the page is brought into sight
                if (pluginsMessage.visible)
                    Qt.callLater(root.revealAsked, pluginsMessage)
            }
        }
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
