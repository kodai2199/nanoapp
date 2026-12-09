pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Layouts
import NanoApp.Theme
import NanoApp.Controls
import NanoApp.Bridge

// Where to move the chosen runs: the user's other projects, then "New project…" with a name. Up, Down, Home and End
// choose, Enter moves, Esc cancels; a refusal is told under the list in words and the sheet stays. The sheet closes when
// the bridge says it is done.
AppFormDialog {
    id: root
    objectName: "moveRunsSheet"

    property var folders: []
    // The projects offered: `{path, name}`.
    property var choices: []
    readonly property int current: picker.current
    readonly property alias nameField: nameField
    readonly property alias list: picker.list
    readonly property bool newChosen: root.current === root.choices.length

    // `own`: the projects the runs are in; when they are all in one, that one is not offered.
    function ask(folders, own) {
        const here = own.length === 1 ? own[0] : ""
        root.folders = folders
        root.choices = Projects.projects.filter(project => project.name !== here && project.path !== here)
            .map(project => ({ path: project.path, name: project.name }))
        picker.current = 0
        root.error = ""
        nameField.text = ""
        root.open()
    }

    function choose(index) {
        picker.choose(index)
    }

    // Enter on the list: a new project without a name asks for it first.
    function go(): void {
        if (root.newChosen && nameField.text.trim() === "")
            nameField.field.forceActiveFocus(Qt.TabFocusReason)
        else
            root.submit()
    }

    title: qsTr("Move %n run(s) to a project", "", root.folders.length)
    width: parent ? Math.min(Theme.finderWidth, parent.width - Theme.space6 * 2) : Theme.finderWidth
    ready: root.newChosen ? nameField.text.trim() !== "" : root.choices.length > 0
    errorName: "moveError"
    cancelText: qsTr("Cancel")
    cancelName: "moveCancel"
    submitText: qsTr("Move")
    submitName: "moveGo"
    initialFocus: root.choices.length === 0 ? nameField.field : picker
    onSubmitted: {
        if (root.newChosen)
            Runs.moveToNew(root.folders, nameField.text)
        else
            Runs.move(root.folders, root.choices[root.current].path)
    }

    Connections {
        target: Runs
        function onDone(action) {
            if (action === "move" && root.opened)
                root.close()
        }
        function onRefused(action, code, detail) {
            if (action === "move" && root.opened)
                root.error = RunWords.tidyReason(action, code, detail)
        }
    }

    AppChoiceList {
        id: picker
        objectName: "moveChoices"
        visible: root.choices.length > 0
        // The projects, then "New project…".
        items: root.choices.map(project => ({ text: project.name, icon: "folder" }))
            .concat([{ text: qsTr("New project…"), icon: "folder-plus" }])
        rowName: "moveChoice"
        textName: "moveChoiceName"
        list.objectName: "moveList"
        Accessible.name: qsTr("Projects")
        Layout.fillWidth: true
        onChosen: root.error = ""
        onActivated: root.go()
        onClicked: index => {
            root.error = ""
            if (index === root.choices.length)
                nameField.field.forceActiveFocus(Qt.MouseFocusReason)
        }
    }

    AppTextField {
        id: nameField
        objectName: "moveNewName"
        field.objectName: "moveNewNameInput"
        field.maximumLength: 80
        visible: root.newChosen
        label: qsTr("Name of the new project")
        Layout.fillWidth: true
        onTextChanged: root.error = ""
        field.Keys.onUpPressed: event => {
            if (root.choices.length > 0) {
                picker.choose(root.choices.length - 1)
                picker.forceActiveFocus(Qt.TabFocusReason)
            } else {
                event.accepted = false
            }
        }
    }
}
