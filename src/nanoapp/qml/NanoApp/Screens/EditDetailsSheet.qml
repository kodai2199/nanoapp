import QtQuick
import QtQuick.Layouts
import NanoApp.Theme
import NanoApp.Controls
import NanoApp.Bridge

// The details of one ended run: Name, Sample and Notes, as the form's Details card has them. Enter saves (Ctrl+Enter
// in Notes), Esc cancels; a refusal is told under the fields in words and the sheet stays. A new name renames the run's
// folder (the bridge does it); the sheet closes when the bridge says it is done.
AppFormDialog {
    id: root
    objectName: "editDetailsSheet"

    property string folder
    // What the fields held when the sheet opened: only what is changed here is saved, the rest stays as the run has it.
    property string firstName
    property string firstSample
    property string firstNotes
    // The box began with notes that are not on the disk: what it says is saved, whatever it is.
    property bool unsaved: false

    readonly property alias nameField: nameField
    readonly property alias sampleField: sampleField
    readonly property alias notesField: notesArea
    readonly property bool changed: nameField.text.trim() !== root.firstName.trim()
        || sampleField.text.trim() !== root.firstSample.trim() || notesArea.text !== root.firstNotes || root.unsaved

    // `notes` may say more than the run's own (`saved`): what the sheet shows is saved with it.
    function edit(folder, name, sample, notes, saved) {
        root.folder = folder
        // a name longer than one can be typed is never cut
        nameField.field.maximumLength = Math.max(80, name.length)
        sampleField.field.maximumLength = Math.max(80, sample.length)
        nameField.text = name
        sampleField.text = sample
        notesArea.text = notes
        root.firstName = nameField.text
        root.firstSample = sampleField.text
        root.firstNotes = notesArea.text
        root.unsaved = notes !== saved
        root.error = ""
        root.open()
    }

    // From a row of the runs list (its `notesAll` is the whole of the notes): the run is not opened.
    function editRow(row) {
        const saved = row.notesAll ?? ""
        root.edit(row.folder, row.name ?? "", row.sample ?? "", Runs.heldNotes[row.folder]?.text ?? saved, saved)
    }

    // Ctrl+Enter in the Notes field saves.
    readonly property AppActions keys: AppActions {
        actions: [{ id: "save", key: "Ctrl+Return", silent: true, run: () => root.save() }] // lint-ok: a key sequence, not shown
    }

    function save() {
        if (!root.opened)
            return
        if (!root.changed) {
            root.close()
            return
        }
        root.error = ""
        const changes = {}
        if (nameField.text.trim() !== root.firstName.trim())
            changes.name = nameField.text
        if (sampleField.text.trim() !== root.firstSample.trim())
            changes.sample = sampleField.text
        if (notesArea.text !== root.firstNotes || root.unsaved)
            changes.notes = notesArea.text
        Runs.editDetails(root.folder, changes)
    }

    title: qsTr("Edit details")
    width: parent ? Math.min(Theme.finderWidth, parent.width - Theme.space6 * 2) : Theme.finderWidth
    errorName: "editError"
    cancelText: qsTr("Cancel")
    cancelName: "editCancel"
    submitText: qsTr("Save")
    submitName: "editSave"
    initialFocus: nameField.field
    onSubmitted: root.save()

    Connections {
        target: Runs
        function onDone(action) {
            if (action === "edit" && root.opened)
                root.close()
        }
        function onRefusedProblem(action, problem) {
            if (action === "edit" && root.opened)
                root.error = Messages.said(problem)
        }
    }

    AppTextField {
        id: nameField
        field.objectName: "editNameInput"
        label: qsTr("Name")
        Layout.fillWidth: true
        onTextChanged: root.error = ""
    }
    AppTextField {
        id: sampleField
        label: qsTr("Sample")
        Layout.fillWidth: true
        onTextChanged: root.error = ""
    }
    AppTextArea {
        id: notesArea
        field.objectName: "editNotesInput"
        label: qsTr("Notes")
        minLines: 3
        maxLines: 6
        field.Keys.onPressed: event => { event.accepted = root.keys.handle(event) }
        Layout.fillWidth: true
    }
}
