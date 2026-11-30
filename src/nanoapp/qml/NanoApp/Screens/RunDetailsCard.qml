import QtQuick
import QtQuick.Layouts
import NanoApp.Theme
import NanoApp.Controls

// What names a run: Name, Sample, Notes and the folder it lives in. With `editable` Name and Sample are fields
// (the page where a run is started, step 9); `notesEditable` makes Notes a field: it says `notesCommitted` when it
// loses the focus or on Ctrl+Enter, and `saved` says so quietly.
Rectangle {
    id: root
    objectName: "runDetailsCard"

    property string title: qsTr("Details")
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
    signal nameEdited(string text)
    signal sampleEdited(string text)
    signal notesCommitted(string text)
    // Ctrl+Enter in Notes, after it committed (the page starts the run with it).
    signal startRequested
    // Ctrl+Shift+Enter in Notes, after it committed (the page adds the form to the queue).
    signal addRequested

    // The text of the notes field is what is kept: said once, when the field is left or Ctrl+Enter is pressed.
    function commit() {
        if (notesEditable && notesArea.text !== notes)
            notesCommitted(notesArea.text)
    }

    implicitHeight: column.implicitHeight + Theme.space4 * 2
    implicitWidth: Theme.cardMinWidth
    radius: Theme.radiusLarge
    color: Theme.surfaceCard
    border.width: Theme.borderWidth
    border.color: Theme.divider
    Layout.fillWidth: true
    Layout.minimumWidth: 0
    Layout.alignment: Qt.AlignTop
    Accessible.role: Accessible.Grouping
    Accessible.name: title

    ColumnLayout {
        id: column
        x: Theme.space4
        y: Theme.space4
        width: parent.width - Theme.space4 * 2
        spacing: Theme.space3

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
                    objectName: "runName"
                    visible: !root.editable
                    text: root.name !== "" ? root.name : qsTr("No name")
                    elide: Text.ElideRight
                    Layout.fillWidth: true
                    Layout.minimumWidth: 0
                }
                AppTextField {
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
                    objectName: "runSample"
                    visible: !root.editable
                    text: root.sample !== "" ? root.sample : qsTr("No sample")
                    elide: Text.ElideRight
                    Layout.fillWidth: true
                    Layout.minimumWidth: 0
                }
                AppTextField {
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
            field.Keys.onPressed: event => {
                if ((event.key === Qt.Key_Return || event.key === Qt.Key_Enter) && (event.modifiers & Qt.ControlModifier)) {
                    // a held key repeats: only its first press acts
                    if (!event.isAutoRepeat) {
                        root.commit()
                        if (event.modifiers & Qt.ShiftModifier)
                            root.addRequested()
                        else
                            root.startRequested()
                    }
                    event.accepted = true
                }
            }
            Layout.fillWidth: true
            Layout.minimumWidth: 0
        }
        AppLabel {
            objectName: "notesSaved"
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
                objectName: "runFolder"
                text: root.folderName
                font.features: Theme.tabularDigits
                wrap: true
                wrapMode: Text.WrapAnywhere
                Layout.fillWidth: true
                Layout.minimumWidth: 0
            }
            AppLabel {
                objectName: "runFolderNote"
                visible: root.folderNote !== ""
                text: root.folderNote
                role: "detail"
                wrap: true
                Layout.fillWidth: true
            }
        }
    }
}
