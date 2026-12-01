pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import NanoApp.Theme
import NanoApp.Controls
import NanoApp.Bridge

// Where to move the chosen runs: the user's other projects, then "New project…" with a name. Up, Down, Home and End
// choose, Enter moves, Esc cancels; a refusal is told under the list in words and the sheet stays. The sheet closes when
// the bridge says it is done.
AppDialog {
    id: root
    objectName: "moveRunsSheet"

    property var folders: []
    // The projects offered: `{path, name}`.
    property var choices: []
    property int current: 0
    property string error

    readonly property alias nameField: nameField
    readonly property alias list: choiceList
    readonly property bool newChosen: root.current === root.choices.length
    readonly property bool ready: root.newChosen ? nameField.text.trim() !== "" : root.choices.length > 0
    readonly property int rowHeight: Theme.controlHeightLarge

    // `own`: the projects the runs are in; when they are all in one, that one is not offered.
    function ask(folders, own) {
        const here = own.length === 1 ? own[0] : ""
        root.folders = folders
        root.choices = Projects.projects.filter(project => project.name !== here && project.path !== here)
            .map(project => ({ path: project.path, name: project.name }))
        root.current = 0
        root.error = ""
        nameField.text = ""
        root.open()
    }

    function choose(index) {
        root.current = Math.max(0, Math.min(root.choices.length, index))
        root.error = ""
        choiceList.positionViewAtIndex(root.current, ListView.Contain)
    }

    function go() {
        if (!root.opened)
            return
        if (root.newChosen && nameField.text.trim() === "") {
            nameField.field.forceActiveFocus(Qt.TabFocusReason)
            return
        }
        root.error = ""
        if (root.newChosen)
            Runs.moveToNew(root.folders, nameField.text)
        else
            Runs.move(root.folders, root.choices[root.current].path)
    }

    title: qsTr("Move %n run(s) to a project", "", root.folders.length)
    width: parent ? Math.min(Theme.finderWidth, parent.width - Theme.space6 * 2) : Theme.finderWidth
    initialFocus: root.choices.length === 0 ? nameField.field : picker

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

    // One Tab stop that holds the focus; the rows are only drawn.
    Control {
        id: picker
        objectName: "moveChoices"
        focusPolicy: Qt.StrongFocus
        padding: 0
        visible: root.choices.length > 0
        Layout.fillWidth: true
        Layout.preferredHeight: Math.min(choiceList.contentHeight, root.rowHeight * 6)
        Accessible.role: Accessible.List
        Accessible.name: qsTr("Projects")

        Keys.onPressed: event => {
            event.accepted = true
            switch (event.key) {
            case Qt.Key_Up:
                root.choose(root.current - 1)
                break
            case Qt.Key_Down:
                root.choose(root.current + 1)
                break
            case Qt.Key_Home:
                root.choose(0)
                break
            case Qt.Key_End:
                root.choose(root.choices.length)
                break
            case Qt.Key_Return:
            case Qt.Key_Enter:
                root.go()
                break
            default:
                event.accepted = false
            }
        }

        ListView {
            id: choiceList
            objectName: "moveList"
            anchors.fill: parent
            clip: true
            // The projects, then "New project…".
            model: root.choices.length + 1
            boundsBehavior: Flickable.StopAtBounds
            currentIndex: root.current
            ScrollBar.vertical: AppScrollBar {}

            delegate: Item {
                id: choice

                required property int index
                readonly property bool isNew: index === root.choices.length
                readonly property bool chosen: root.current === index

                objectName: "moveChoice"
                width: choiceList.width
                height: root.rowHeight
                Accessible.role: Accessible.ListItem
                Accessible.name: label.text
                Accessible.selected: chosen

                Rectangle {
                    anchors.fill: parent
                    radius: Theme.radiusMedium
                    color: choice.chosen ? Theme.surfaceSelected : area.containsMouse ? Theme.surfaceHover : Theme.clear
                    border.width: choice.chosen && picker.visualFocus ? Theme.focusWidth : 0
                    border.color: Theme.accent
                }
                RowLayout {
                    anchors.fill: parent
                    anchors.leftMargin: Theme.space3
                    anchors.rightMargin: Theme.space3
                    spacing: Theme.space2

                    Icon {
                        name: choice.isNew ? "folder-plus" : "folder"
                        size: Theme.iconSmall
                        color: choice.chosen ? Theme.accent : Theme.textMuted
                        Layout.alignment: Qt.AlignVCenter
                    }
                    AppLabel {
                        id: label
                        objectName: "moveChoiceName"
                        text: choice.isNew ? qsTr("New project…") : root.choices[choice.index]?.name ?? ""
                        font.weight: choice.chosen ? Theme.weightBold : Theme.weightRegular
                        elide: Text.ElideRight
                        Layout.fillWidth: true
                        Layout.alignment: Qt.AlignVCenter
                    }
                }

                MouseArea {
                    id: area
                    anchors.fill: parent
                    hoverEnabled: true
                    onPressed: picker.forceActiveFocus(Qt.MouseFocusReason)
                    onClicked: {
                        root.choose(choice.index)
                        if (choice.isNew)
                            nameField.field.forceActiveFocus(Qt.MouseFocusReason)
                    }
                    onDoubleClicked: root.go()
                }
            }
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
        onAccepted: root.go()
        onTextChanged: root.error = ""
        field.Keys.onUpPressed: event => {
            if (root.choices.length > 0) {
                root.choose(root.choices.length - 1)
                picker.forceActiveFocus(Qt.TabFocusReason)
            } else {
                event.accepted = false
            }
        }
    }
    AppLabel {
        objectName: "moveError"
        visible: root.error !== ""
        text: root.error
        role: "detail"
        color: Theme.danger
        wrap: true
        Layout.fillWidth: true
        Layout.minimumWidth: 0
    }

    buttons: [
        AppButton {
            objectName: "moveCancel"
            text: qsTr("Cancel")
            onClicked: root.close()
        },
        AppButton {
            objectName: "moveGo"
            text: qsTr("Move")
            variant: "accent"
            enabled: root.ready
            onClicked: root.go()
        }
    ]
}
