import QtQuick
import QtQuick.Layouts
import NanoApp.Theme
import NanoApp.Controls
import NanoApp.Bridge

// The details of one ended run: Name, Sample and Notes, as the form's Details card has them. Enter saves (Ctrl+Enter
// in Notes), Esc cancels; a refusal is told under the fields in words and the sheet stays. A new name renames the run's
// folder (the bridge does it); the sheet closes when the bridge says it is done.
AppDialog {
    id: root
    objectName: "editDetailsSheet"

    property string folder
    property string error
    // What the fields held when the sheet opened: nothing to save while they still do.
    property string firstName
    property string firstSample
    property string firstNotes

    readonly property alias nameField: nameField
    readonly property alias sampleField: sampleField
    readonly property alias notesField: notesArea
    readonly property bool changed: nameField.text !== root.firstName || sampleField.text !== root.firstSample
        || notesArea.text !== root.firstNotes

    function edit(folder, name, sample, notes) {
        root.folder = folder
        root.firstName = name
        root.firstSample = sample
        root.firstNotes = notes
        nameField.text = name
        sampleField.text = sample
        notesArea.text = notes
        root.error = ""
        root.open()
    }

    // From a row of the runs list (its `notesAll` is the whole of the notes): the run is not opened.
    function editRow(row) {
        root.edit(row.folder, row.name ?? "", row.sample ?? "", row.notesAll ?? "")
    }

    function save() {
        if (!root.opened)
            return
        if (!root.changed) {
            root.close()
            return
        }
        root.error = ""
        Runs.editDetails(root.folder, nameField.text, sampleField.text, notesArea.text)
    }

    title: qsTr("Edit details")
    width: parent ? Math.min(Theme.finderWidth, parent.width - Theme.space6 * 2) : Theme.finderWidth
    initialFocus: nameField.field

    Connections {
        target: Runs
        function onDone(action) {
            if (action === "edit" && root.opened)
                root.close()
        }
        function onRefused(action, code, detail) {
            if (action === "edit" && root.opened)
                root.error = RunWords.tidyReason(action, code, detail)
        }
    }

    AppTextField {
        id: nameField
        objectName: "editName"
        field.objectName: "editNameInput"
        field.maximumLength: 80
        label: qsTr("Name")
        Layout.fillWidth: true
        onAccepted: root.save()
        onTextChanged: root.error = ""
    }
    AppTextField {
        id: sampleField
        objectName: "editSample"
        field.objectName: "editSampleInput"
        field.maximumLength: 80
        label: qsTr("Sample")
        Layout.fillWidth: true
        onAccepted: root.save()
        onTextChanged: root.error = ""
    }
    AppTextArea {
        id: notesArea
        objectName: "editNotes"
        field.objectName: "editNotesInput"
        label: qsTr("Notes")
        minLines: 3
        maxLines: 6
        field.Keys.onPressed: event => {
            if ((event.key === Qt.Key_Return || event.key === Qt.Key_Enter) && (event.modifiers & Qt.ControlModifier)) {
                if (!event.isAutoRepeat)
                    root.save()
                event.accepted = true
            }
        }
        Layout.fillWidth: true
    }
    AppLabel {
        objectName: "editError"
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
            objectName: "editCancel"
            text: qsTr("Cancel")
            onClicked: root.close()
        },
        AppButton {
            objectName: "editSave"
            text: qsTr("Save")
            variant: "accent"
            onClicked: root.save()
        }
    ]
}
