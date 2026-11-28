pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Layouts
import NanoApp.Theme
import NanoApp.Controls
import NanoApp.Bridge

// The experiment groups of the chosen user; nested ones are indented.
ScreenPage {
    id: root
    objectName: "groupsScreen"
    title: qsTr("Experiment groups")
    mainItem: root.empty ? welcomeButton : groupsList
    dialogOpen: newDialog.opened || removeDialog.opened
    onLeaving: Shell.leaveUser()

    readonly property bool empty: Groups.groups.length === 0
    readonly property string query: search.text.trim().toLowerCase()
    readonly property var rows: Groups.groups.filter(
        group => root.query === "" || group.path.toLowerCase().includes(root.query))
    // "Inside" choices of the new-group dialog: the top level and every existing group.
    readonly property var places: [{ value: "", text: qsTr("Top level") }].concat(
        Groups.groups.map(group => ({ value: group.path, text: group.path.split("/").join(" / ") })))
    property string message
    property string removePath
    property string removeName
    property int removeRuns
    readonly property int maxName: 80

    function select(path) {
        const index = root.rows.findIndex(row => row.path === path)
        if (index >= 0)
            groupsList.currentIndex = index
    }

    // Read the groups again, keeping the selected row where it still is.
    function refreshList() {
        const row = root.rows[groupsList.currentIndex]
        Groups.refresh()
        if (row)
            root.select(row.path)
    }

    onRefresh: root.refreshList()

    function open() {
        root.message = ""
        const row = root.rows[groupsList.currentIndex]
        if (row && Shell.chooseGroup(row.path))
            root.advance()
    }

    // The new-group dialog starts at the level of the selected group.
    function openNew() {
        const row = root.rows[groupsList.currentIndex]
        newDialog.inside = row ? row.parent : ""
        newDialog.open()
    }

    function create() {
        newDialog.error = ""
        const path = Groups.createIn(newDialog.inside, nameField.text)
        if (path === "")
            return
        newDialog.close()
        search.text = ""
        root.select(path)
    }

    function askRemove(row) {
        root.message = ""
        const runs = Groups.runCount(row.path)
        if (root.message !== "")
            return
        root.removePath = row.path
        root.removeName = row.name
        root.removeRuns = runs
        removeDialog.open()
    }

    Component.onCompleted: root.select(Shell.lastGroup)

    Keys.onPressed: event => {
        if (event.key === Qt.Key_N && (event.modifiers & Qt.ControlModifier)) {
            root.openNew()
            event.accepted = true
        }
    }

    Connections {
        target: Groups
        function onFailed(code, detail) {
            const sentence = Messages.text(code, detail)
            if (newDialog.opened) {
                newDialog.error = sentence
            } else {
                root.message = sentence
                // What it names is gone: show the list as it is now.
                if (code === "not-found")
                    root.refreshList()
            }
        }
    }

    Connections {
        target: Shell
        function onFailed(code, detail) {
            root.message = Messages.text(code, detail)
            if (code === "not-found")
                root.refreshList()
        }
    }

    AppMessage {
        objectName: "groupsMessage"
        visible: root.message !== ""
        tone: "error"
        text: root.message
        closeLabel: qsTr("Close")
        onClosed: root.message = ""
        Layout.fillWidth: true
    }

    AppSearchField {
        id: search
        objectName: "groupsSearch"
        field.objectName: "groupsSearchInput"
        field.maximumLength: root.maxName
        visible: !root.empty
        placeholderText: qsTr("Search groups")
        clearLabel: qsTr("Clear the search")
        Layout.fillWidth: true
        onAccepted: root.open()
        Keys.onDownPressed: groupsList.forceActiveFocus()
    }

    AppEmptyState {
        objectName: "groupsWelcome"
        visible: root.empty
        iconName: "folder-plus"
        title: qsTr("No experiment groups yet")
        text: qsTr("A group holds the runs of one experiment. Create the first one to begin.")
        Layout.fillWidth: true
        Layout.fillHeight: true

        AppButton {
            id: welcomeButton
            objectName: "welcomeNewGroup"
            text: qsTr("New group")
            iconName: "folder-plus"
            variant: "accent"
            onClicked: root.openNew()
        }
    }

    AppCard {
        visible: !root.empty
        padding: 0
        Layout.fillWidth: true
        Layout.fillHeight: true
        Layout.maximumHeight: groupsList.implicitHeight

        AppList {
            id: groupsList
            objectName: "groupsList"
            cornerRadius: Theme.radiusLarge - Theme.borderWidth
            label: qsTr("Experiment groups")
            model: root.rows
            Layout.fillWidth: true
            Layout.fillHeight: true
            onActivated: root.open()
            Keys.onPressed: event => {
                if (root.typeInto(search, event))
                    event.accepted = true
            }
            Keys.onDeletePressed: {
                const row = root.rows[groupsList.currentIndex]
                if (row)
                    root.askRemove(row)
            }

            delegate: AppListRow {
                id: row
                required property var modelData
                required property int index
                title: row.modelData.name
                subtitle: [row.modelData.parent.split("/").join(" / "),
                           root.runsText(row.modelData.runs, row.modelData.lastRun)]
                    .filter(part => part !== "").join(" · ")
                iconName: "folder"
                leftPadding: Theme.space4 + row.modelData.depth * Theme.space5

                AppIconButton {
                    objectName: "removeGroup"
                    label: qsTr("Remove %1").arg(row.modelData.name)
                    iconName: "trash-2"
                    focusPolicy: Qt.NoFocus
                    onClicked: root.askRemove(row.modelData)
                }
            }

            emptyItem: AppEmptyState {
                iconName: "search"
                title: qsTr("No group matches")
                text: qsTr("Try another name, or clear the search.")
            }
        }
    }

    RowLayout {
        visible: !root.empty
        spacing: Theme.space2
        Layout.fillWidth: true

        Item {
            Layout.fillWidth: true
        }

        AppButton {
            objectName: "newGroup"
            text: qsTr("New group")
            iconName: "folder-plus"
            onClicked: root.openNew()
        }

        AppButton {
            objectName: "openGroup"
            text: qsTr("Open")
            variant: "accent"
            enabled: groupsList.count > 0
            onClicked: root.open()
        }
    }

    Item {
        visible: !root.empty
        Layout.fillWidth: true
        Layout.fillHeight: true
    }

    AppDialog {
        id: newDialog
        objectName: "newGroupDialog"
        title: qsTr("New group")
        initialFocus: nameField.field
        property string error
        property string inside
        onAboutToShow: {
            nameField.text = ""
            newDialog.error = ""
            placeBox.currentValue = newDialog.inside
        }
        onAboutToHide: root.focusMain()

        AppTextField {
            id: nameField
            objectName: "newGroupName"
            field.objectName: "newGroupNameInput"
            field.maximumLength: root.maxName
            label: qsTr("Name")
            placeholderText: qsTr("For example Transfer curves")
            errorText: newDialog.error
            Layout.fillWidth: true
            onAccepted: root.create()
            onTextChanged: newDialog.error = ""
        }

        AppComboBox {
            id: placeBox
            objectName: "newGroupInside"
            field.objectName: "newGroupInsideInput"
            label: qsTr("Inside")
            model: root.places
            currentValue: newDialog.inside
            onActivated: value => newDialog.inside = value
            Layout.fillWidth: true
        }

        buttons: [
            AppButton {
                objectName: "newGroupCancel"
                text: qsTr("Cancel")
                onClicked: newDialog.close()
            },
            AppButton {
                objectName: "newGroupCreate"
                text: qsTr("Create")
                variant: "accent"
                onClicked: root.create()
            }
        ]
    }

    AppConfirmDialog {
        id: removeDialog
        objectName: "removeGroupDialog"
        title: qsTr("Remove group")
        message: qsTr("Remove %1? It, with the groups inside it and %n run(s), moves to the trash. Nothing is deleted outright.", "", root.removeRuns)
            .arg(root.removeName)
        confirmText: qsTr("Move to trash")
        cancelText: qsTr("Cancel")
        danger: true
        onConfirmed: Groups.remove(root.removePath, root.removeRuns)
        onAboutToHide: root.focusMain()
    }
}
