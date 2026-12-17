import QtQuick
import QtQuick.Dialogs
import QtQuick.Layouts
import NanoApp.Theme
import NanoApp.Controls
// A file parameter: "Choose…" opens a file dialog (filtered by `suffixes`); what was chosen shows by
// name and size; when it changed on disk, "<name> changed on disk · Read again". The bytes never come
// here: `entry` is what `Run.files[name]` says ({name, size, changed}; {} before one is chosen), and
// a chosen file leaves as `chosen(url)` for the bridge to read.
ColumnLayout {
    id: root

    property var entry: ({})
    property var suffixes: []
    // the field's name, said with the button (the button itself says only what it does)
    property string label
    readonly property bool has: (root.entry.name ?? "") !== ""
    // a hook reads the file for the fields it fills in: what the line says meanwhile, and before a file is chosen
    property bool hint: false
    property bool reading: false
    readonly property bool changed: root.has && root.entry.changed === true
    // The button, and the dialog it opens: tests reach them here.
    property alias field: chooser
    property alias dialog: dialog
    readonly property alias fileName: nameLabel
    readonly property alias fileSize: sizeLabel
    readonly property alias fileHint: hintLabel
    readonly property alias fileChanged: changedLabel
    readonly property alias readAgainButton: readButton

    // A file was accepted in the dialog: its URL as given.
    signal chosen(string url)
    // "Read again" on a file that changed on disk.
    signal readAgain

    // What the dialog does when it accepts (and what a test does in its place).
    function pick(url): void {
        root.chosen(url.toString())
    }

    spacing: Theme.space1

    RowLayout {
        spacing: Theme.space3
        Layout.fillWidth: true
        Layout.minimumWidth: 0

        AppButton {
            id: chooser
            Layout.minimumWidth: implicitWidth
            text: qsTr("Choose…")
            Accessible.description: root.label
            onClicked: dialog.open()
        }
        AppLabel {
            id: nameLabel
            objectName: "fileName"
            text: root.reading && root.has ? qsTr("Reading %1…").arg(root.entry.name) : root.has ? root.entry.name : qsTr("No file chosen")
            role: root.has ? "body" : "muted"
            elide: Text.ElideMiddle
            Layout.fillWidth: true
            Layout.minimumWidth: 0
        }
        AppLabel {
            id: sizeLabel
            objectName: "fileSize"
            visible: root.has
            text: root.has ? ExperimentWords.fileSize(root.entry.size ?? 0) : ""
            role: "muted"
            font.features: Theme.tabularDigits
        }
    }
    AppLabel {
        id: hintLabel
        objectName: "fileHint"
        visible: root.hint && !root.has
        text: qsTr("Choose a file: its columns and how it is read show here")
        role: "small"
        wrap: true
        Layout.fillWidth: true
        Layout.minimumWidth: 0
    }
    ColumnLayout {
        visible: root.changed
        spacing: Theme.space1
        Layout.fillWidth: true
        Layout.minimumWidth: 0

        AppLabel {
            id: changedLabel
            objectName: "fileChanged"
            text: root.has ? qsTr("%1 changed on disk").arg(root.entry.name) : ""
            role: "small"
            color: Theme.warning
            wrap: true
            Layout.fillWidth: true
            Layout.minimumWidth: 0
        }
        AppButton {
            id: readButton
            objectName: "readAgainButton"
            Layout.minimumWidth: implicitWidth
            Layout.alignment: Qt.AlignLeft
            text: qsTr("Read again")
            small: true
            onClicked: root.readAgain()
        }
    }
    FileDialog {
        id: dialog
        title: qsTr("Choose a file")
        fileMode: FileDialog.OpenFile
        nameFilters: root.suffixes.length > 0 ? [ExperimentWords.fileFilter(root.suffixes)] : []
        onAccepted: root.pick(dialog.selectedFile)
    }
}
