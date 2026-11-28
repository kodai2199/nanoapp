pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Layouts
import NanoApp.Theme
import NanoApp.Controls
import NanoApp.Bridge

// The users of the data folder, the last one used first and selected.
ScreenPage {
    id: root
    objectName: "usersScreen"
    title: qsTr("Users")
    mainItem: root.empty ? welcomeButton : usersList
    dialogOpen: newDialog.opened || removeDialog.opened

    readonly property bool empty: Users.users.length === 0
    readonly property string query: search.text.trim().toLowerCase()
    readonly property var rows: Users.users.filter(
        user => root.query === "" || user.name.toLowerCase().includes(root.query))
    // A failure outside a dialog, as a sentence.
    property string message
    // The warning about the damaged settings file is closed for this session.
    property bool settingsWarningClosed: false
    property string removeFolder
    property string removeName
    property int removeRuns
    readonly property int maxName: 80

    // Read the data folder again, keeping the selected row where it still is.
    function refreshList() {
        const row = root.rows[usersList.currentIndex]
        Settings.refreshProblem()
        Users.refresh()
        if (row)
            root.select(row.folder)
    }

    onRefresh: root.refreshList()

    function select(folder) {
        const index = root.rows.findIndex(row => row.folder === folder)
        if (index >= 0)
            usersList.currentIndex = index
    }

    function open() {
        root.message = ""
        const row = root.rows[usersList.currentIndex]
        if (row && Shell.chooseUser(row.folder))
            root.advance()
    }

    function create() {
        newDialog.error = ""
        const folder = Users.create(nameField.text)
        if (folder === "")
            return
        newDialog.close()
        search.text = ""
        root.select(folder)
    }

    function askRemove(row) {
        root.message = ""
        const runs = Users.runCount(row.folder)
        if (root.message !== "")
            return
        root.removeFolder = row.folder
        root.removeName = row.name
        root.removeRuns = runs
        removeDialog.open()
    }

    Keys.onPressed: event => {
        if (event.key === Qt.Key_N && (event.modifiers & Qt.ControlModifier)) {
            newDialog.open()
            event.accepted = true
        }
    }

    Connections {
        target: Users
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

    Connections {
        target: Language
        function onFailed(code, detail) {
            root.message = Messages.text(code, detail)
        }
    }

    AppMessage {
        objectName: "usersSettingsWarning"
        visible: Shell.settingsProblem !== "" && !root.settingsWarningClosed
        tone: "warning"
        text: Messages.damagedSettings(Shell.settingsProblem)
        closeLabel: qsTr("Close")
        onClosed: root.settingsWarningClosed = true
        Layout.fillWidth: true
    }

    AppMessage {
        objectName: "usersFolderWarning"
        visible: Settings.problem !== ""
        tone: "warning"
        text: Messages.text(Settings.problem, Settings.problemDetail)
        actionLabel: qsTr("Open the settings")
        actionButton.objectName: "usersFolderWarningAction"
        onAction: root.openSettings()
        Layout.fillWidth: true
    }

    AppMessage {
        objectName: "usersMessage"
        visible: root.message !== ""
        tone: "error"
        text: root.message
        closeLabel: qsTr("Close")
        onClosed: root.message = ""
        Layout.fillWidth: true
    }

    AppSearchField {
        id: search
        objectName: "usersSearch"
        field.objectName: "usersSearchInput"
        field.maximumLength: root.maxName
        visible: !root.empty
        placeholderText: qsTr("Search users")
        clearLabel: qsTr("Clear the search")
        Layout.fillWidth: true
        onAccepted: root.open()
        Keys.onDownPressed: usersList.forceActiveFocus()
    }

    AppEmptyState {
        objectName: "usersWelcome"
        visible: root.empty
        iconName: "users"
        title: qsTr("Welcome to NanoApp")
        text: qsTr("Create the first user to begin. Your data is kept in %1.").arg(Shell.dataFolder)
        Layout.fillWidth: true
        Layout.fillHeight: true

        AppButton {
            id: welcomeButton
            objectName: "welcomeNewUser"
            text: qsTr("New user")
            iconName: "user-plus"
            variant: "accent"
            onClicked: newDialog.open()
        }
    }

    AppCard {
        visible: !root.empty
        padding: 0
        Layout.fillWidth: true
        Layout.fillHeight: true
        Layout.maximumHeight: usersList.implicitHeight

        AppList {
            id: usersList
            objectName: "usersList"
            cornerRadius: Theme.radiusLarge - Theme.borderWidth
            label: qsTr("Users")
            model: root.rows
            Layout.fillWidth: true
            Layout.fillHeight: true
            onActivated: root.open()
            Keys.onPressed: event => {
                if (root.typeInto(search, event))
                    event.accepted = true
            }
            Keys.onDeletePressed: {
                const row = root.rows[usersList.currentIndex]
                if (row)
                    root.askRemove(row)
            }

            delegate: AppListRow {
                id: row
                required property var modelData
                required property int index
                title: row.modelData.name
                subtitle: root.runsText(row.modelData.runs, row.modelData.lastRun)
                iconName: "user"

                AppIconButton {
                    objectName: "removeUser"
                    label: qsTr("Remove %1").arg(row.modelData.name)
                    iconName: "trash-2"
                    focusPolicy: Qt.NoFocus
                    onClicked: root.askRemove(row.modelData)
                }
            }

            emptyItem: AppEmptyState {
                iconName: "search"
                title: qsTr("No user matches")
                text: qsTr("Try another name, or clear the search.")
            }
        }
    }

    RowLayout {
        spacing: Theme.space2
        Layout.fillWidth: true

        AppComboBox {
            objectName: "languageBox"
            field.objectName: "languageBoxInput"
            field.Accessible.name: qsTr("Language")
            model: Language.languages.map(entry => ({ value: entry.code, text: entry.name }))
            currentValue: Language.language
            onActivated: value => Language.setLanguage(value)
            Layout.fillWidth: false
            Layout.alignment: Qt.AlignVCenter
        }

        Item {
            Layout.fillWidth: true
        }

        AppButton {
            objectName: "newUser"
            visible: !root.empty
            text: qsTr("New user")
            iconName: "user-plus"
            onClicked: newDialog.open()
        }

        AppButton {
            objectName: "openUser"
            visible: !root.empty
            text: qsTr("Open")
            variant: "accent"
            enabled: usersList.count > 0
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
        objectName: "newUserDialog"
        title: qsTr("New user")
        initialFocus: nameField.field
        property string error
        onAboutToShow: {
            nameField.text = ""
            newDialog.error = ""
        }
        onAboutToHide: root.focusMain()

        AppTextField {
            id: nameField
            objectName: "newUserName"
            field.objectName: "newUserNameInput"
            field.maximumLength: root.maxName
            label: qsTr("Name")
            placeholderText: qsTr("For example Anna Rossi")
            errorText: newDialog.error
            Layout.fillWidth: true
            onAccepted: root.create()
            onTextChanged: newDialog.error = ""
        }

        buttons: [
            AppButton {
                objectName: "newUserCancel"
                text: qsTr("Cancel")
                onClicked: newDialog.close()
            },
            AppButton {
                objectName: "newUserCreate"
                text: qsTr("Create")
                variant: "accent"
                onClicked: root.create()
            }
        ]
    }

    AppConfirmDialog {
        id: removeDialog
        objectName: "removeUserDialog"
        title: qsTr("Remove user")
        message: qsTr("Remove %1? Their folder, with %n run(s), moves to the trash. Nothing is deleted outright.", "", root.removeRuns)
            .arg(root.removeName)
        confirmText: qsTr("Move to trash")
        cancelText: qsTr("Cancel")
        danger: true
        onConfirmed: Users.remove(root.removeFolder, root.removeRuns)
        onAboutToHide: root.focusMain()
    }
}
