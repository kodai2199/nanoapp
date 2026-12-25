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
    // A quiet line under the title.
    property string help
    property string name
    property string sample
    property string notes
    // Which run the card shows: its visit and its folder, a line each. Text typed for one run is said for that run
    // before another's comes into the box; the same visit in another folder is a run that moved.
    property string runKey
    // The notes shown are on no disk yet: a write was refused, and leaving the box asks for it again.
    property bool unsaved: false
    property string folderName
    // Under the folder name: what that name is (the page where the run starts says it).
    property string folderNote
    property bool editable: false
    property bool notesEditable: true
    property bool locked: false
    property bool saved: false
    // What the box was last filled with or said, and for which run (`runKey`): it was typed in since when it holds anything else.
    property string filledNotes
    property string filledKey
    readonly property alias notesField: notesArea
    readonly property alias runName: nameLabel
    readonly property alias runSample: sampleLabel
    readonly property alias runFolder: folderLabel
    readonly property alias notesSaved: savedLabel
    readonly property alias nameField: nameField
    readonly property alias sampleField: sampleField
    readonly property alias fieldsCorner: corner
    readonly property alias titleLabel: titleLabel
    readonly property alias folderNoteLine: folderNoteLabel
    signal nameEdited(string text)
    signal sampleEdited(string text)
    // `over` is what the box said before
    signal notesCommitted(string folder, string text, string over)
    // Ctrl+Enter in Notes, after it committed (the page starts the run with it).
    signal startRequested
    // Ctrl+Shift+Enter in Notes, after it committed (the page adds the form to the queue).
    signal addRequested

    // Ctrl+Enter in the Notes field starts the run, Ctrl+Shift+Enter queues it (the footer tells both).
    // A property, not an `id` in the card's content: nothing else holds this object, and the engine's
    // collector could free its functions before the first key (`keys.handle` was then not a function);
    // a property keeps it.
    readonly property AppActions keys: AppActions {
        actions: [
            { id: "add", key: "Ctrl+Shift+Return", silent: true, run: () => { root.commit(true); root.addRequested() } }, // lint-ok: a key sequence, not shown
            { id: "start", key: "Ctrl+Return", silent: true, run: () => { root.commit(true); root.startRequested() } } // lint-ok: a key sequence, not shown
        ]
    }

    // The person came back to the box while its text was refused: leaving it again saves it, whatever the
    // record says by then. A window that closes is not that.
    property bool again: false

    // The queue moved on in the middle of a sentence: it ends in the run it is about, and the box is the next
    // run's once left.
    property bool midSentence: false

    // The text of the notes field is what is kept: said once, when the field is left or Ctrl+Enter is pressed.
    function commit(leaving) {
        const send = notesArea.text !== filledNotes || (leaving && again && unsaved)
        again = false
        if (notesEditable && send)
            say()
        if (filledKey !== runKey)
            refill()
    }
    function say() {
        const over = filledNotes
        filledNotes = notesArea.text
        notesCommitted(filledKey.split("\n")[1] ?? "", notesArea.text, over)
    }
    function refill() {
        const moved = runKey.split("\n")[0] === filledKey.split("\n")[0]
        filledKey = runKey
        midSentence = false
        if (!moved)
            fillNotes()
    }
    // Typing ends a binding of the text for good, so the box is filled by hand.
    function fillNotes() {
        filledNotes = notes
        notesArea.text = notes
    }
    onRunKeyChanged: {
        const other = runKey.split("\n")[0] !== filledKey.split("\n")[0]
        const typed = notesArea.text !== filledNotes
        if (other && editable && notesEditable && notesArea.field.activeFocus && (typed || midSentence)) {
            midSentence = true
            if (typed)
                say() // what there is of it is safe now
        } else if (other && typed)
            commit(false)
        else
            refill()
    }
    onNotesChanged: if (filledKey === runKey && notesArea.text === filledNotes) fillNotes()

    // The note ("· optional") sits right after the title; it goes under the title when the two do not fit on one line.
    GridLayout {
        id: head
        readonly property bool oneLine: !corner.visible
            || titleLabel.implicitWidth + columnSpacing + cornerSize.width <= width
        columns: oneLine ? 3 : 1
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
            text: root.title
            role: root.help !== "" ? "strong" : "name"
            elide: Text.ElideRight
            Layout.fillWidth: !head.oneLine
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
        // keeps the title and the note at the left
        Item {
            visible: head.oneLine
            Layout.fillWidth: true
        }
    }
    AppLabel {
        visible: root.help !== ""
        text: root.help
        role: "muted"
        wrap: true
        Layout.fillWidth: true
        Layout.preferredWidth: 0
        Layout.minimumWidth: 0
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
        label: qsTr("Notes")
        labelRole: "muted" // lint-ok: a role name, not shown
        readOnly: !root.notesEditable
    lively: root.locked && root.notesEditable
        field.objectName: "runNotesInput"
        field.onActiveFocusChanged: field.activeFocus ? root.again = root.unsaved : root.commit(true)
        field.Keys.onPressed: event => { event.accepted = root.keys.handle(event) }
        Layout.fillWidth: true
        Layout.minimumWidth: 0
    }
    AppLabel {
        id: unsavedLabel
        objectName: "notesUnsaved"
        visible: root.unsaved
        text: qsTr("Not saved yet: leave the box again to save")
        color: Theme.danger
        wrap: true
        Layout.fillWidth: true
        Layout.minimumWidth: 0
    }
    AppLabel {
        id: savedLabel
        visible: root.saved && !root.unsaved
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
            visible: root.folderNote !== ""
            text: root.folderNote
            role: "detail"
            wrap: true
            Layout.fillWidth: true
        }
    }
}
