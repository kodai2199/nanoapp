import QtQuick
import QtQuick.Layouts
import NanoApp.Theme
import NanoApp.Controls

// What names a run: Name, Sample, Notes and the folder it lives in. With `editable` Name and Sample are fields
// (the page where a run is started, step 9); `notesEditable` makes Notes a field: it says `notesCommitted` when it
// loses the focus or on Ctrl+Enter, and `saved` says so quietly.
AppCard {
    id: root
    spacing: Theme.space3
    headed: false
    title: qsTr("Details")
    objectName: "runDetailsCard"

    property string cornerText
    property string name
    property string sample
    property string notes
    property string folderName
    // Under the folder name: what that name is (the page where the run starts says it).
    property string folderNote
    property bool editable: false
    property bool notesEditable: true
    property bool locked: false
    property bool saved: false
    readonly property alias notesField: notesArea
    readonly property alias runName: nameLabel
    readonly property alias runSample: sampleLabel
    readonly property alias runFolder: folderLabel
    readonly property alias notesSaved: savedLabel
    readonly property alias nameField: nameField
    readonly property alias sampleField: sampleField
    readonly property alias detailsTitle: titleLabel
    readonly property alias fieldsCorner: corner
    readonly property alias folderNoteLine: folderNoteLabel
    signal nameEdited(string text)
    signal sampleEdited(string text)
    signal notesCommitted(string text)
    // Ctrl+Enter in Notes, after it committed (the page starts the run with it).
    signal startRequested
    // Ctrl+Shift+Enter in Notes, after it committed (the page adds the form to the queue).
    signal addRequested

    // Ctrl+Enter in the Notes field starts the run, Ctrl+Shift+Enter queues it (the footer tells both).
    AppActions {
        id: keys
        actions: [
            { id: "add", key: "Ctrl+Shift+Return", silent: true, run: () => { root.commit(); root.addRequested() } }, // lint-ok: a key sequence, not shown
            { id: "start", key: "Ctrl+Return", silent: true, run: () => { root.commit(); root.startRequested() } } // lint-ok: a key sequence, not shown
        ]
    }

    // The text of the notes field is what is kept: said once, when the field is left or Ctrl+Enter is pressed.
    function commit() {
        if (notesEditable && notesArea.text !== notes)
            notesCommitted(notesArea.text)
    }



    // The title is never cut: the note goes under it when the two do not fit on one line.
    GridLayout {
        id: head
        readonly property bool oneLine: !corner.visible
            || titleLabel.implicitWidth + columnSpacing + cornerSize.width <= width
        columns: oneLine ? 2 : 1
        columnSpacing: Theme.space2
        rowSpacing: Theme.space1
        Layout.fillWidth: true

        // The note's width on one line (a wrapped label's own width depends on the choice).
        TextMetrics {
            id: cornerSize
            font: corner.font
            text: corner.text
        }
        AppLabel {
            id: titleLabel
            objectName: "runDetailsTitle"
            text: root.title
            role: "name"
            elide: Text.ElideRight
            Layout.fillWidth: true
            Layout.minimumWidth: 0
        }
        AppLabel {
            id: corner
            objectName: "fieldsCorner"
            visible: root.cornerText !== ""
            text: root.cornerText
            role: "muted"
            wrap: !head.oneLine
            Layout.fillWidth: !head.oneLine
        }
    }
    RowLayout {
        spacing: Theme.space3
        Layout.fillWidth: true

        ColumnLayout {
            spacing: Theme.space1
            Layout.fillWidth: true
            Layout.preferredWidth: 0
            Layout.alignment: Qt.AlignTop

            AppLabel {
                text: qsTr("Name")
                role: "muted"
            }
            AppLabel {
                id: nameLabel
                objectName: "runName"
                visible: !root.editable
                text: root.name !== "" ? root.name : qsTr("No name")
                elide: Text.ElideRight
                Layout.fillWidth: true
                Layout.minimumWidth: 0
            }
            AppTextField {
                id: nameField
                objectName: "runNameField"
                visible: root.editable
                enabled: !root.locked
                text: root.name
                field.objectName: "runNameInput"
                field.onTextEdited: root.nameEdited(text)
                Layout.fillWidth: true
                Layout.minimumWidth: 0
            }
        }
        ColumnLayout {
            spacing: Theme.space1
            Layout.fillWidth: true
            Layout.preferredWidth: 0
            Layout.alignment: Qt.AlignTop

            AppLabel {
                text: qsTr("Sample")
                role: "muted"
            }
            AppLabel {
                id: sampleLabel
                visible: !root.editable
                text: root.sample !== "" ? root.sample : qsTr("No sample")
                elide: Text.ElideRight
                Layout.fillWidth: true
                Layout.minimumWidth: 0
            }
            AppTextField {
                id: sampleField
                objectName: "runSampleField"
                visible: root.editable
                enabled: !root.locked
                text: root.sample
                field.objectName: "runSampleInput"
                field.onTextEdited: root.sampleEdited(text)
                Layout.fillWidth: true
                Layout.minimumWidth: 0
            }
        }
    }
    AppTextArea {
        id: notesArea
        objectName: "runNotes"
        label: qsTr("Notes")
        labelRole: "muted" // lint-ok: a role name, not shown
        readOnly: !root.notesEditable
    lively: root.locked && root.notesEditable
        text: root.notes
        field.objectName: "runNotesInput"
        field.onActiveFocusChanged: if (!field.activeFocus) root.commit()
        field.Keys.onPressed: event => { event.accepted = keys.handle(event) }
        Layout.fillWidth: true
        Layout.minimumWidth: 0
    }
    AppLabel {
        id: savedLabel
        visible: root.saved
        text: qsTr("Saved")
        role: "muted"
    }
    ColumnLayout {
        visible: root.folderName !== ""
        spacing: Theme.space1
        Layout.fillWidth: true

        AppLabel {
            text: qsTr("Saved as")
            role: "muted"
        }
        AppLabel {
            id: folderLabel
            objectName: "runFolder"
            text: root.folderName
            font.features: Theme.tabularDigits
            wrap: true
            wrapMode: Text.WrapAnywhere
            Layout.fillWidth: true
            Layout.minimumWidth: 0
        }
        AppLabel {
            id: folderNoteLabel
            objectName: "runFolderNote"
            visible: root.folderNote !== ""
            text: root.folderNote
            role: "detail"
            wrap: true
            Layout.fillWidth: true
        }
    }
}
