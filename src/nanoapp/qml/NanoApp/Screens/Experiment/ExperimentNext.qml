pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Layouts
import NanoApp.Theme
import NanoApp.Controls
import NanoApp.Bridge
import NanoApp.Screens

// A copy of the set-up for the next run, in amber, under the folded rows while a run goes. It shows "was …" beside
// each value it changed (`was`: the values when it opened) and adds to the runs queue; it never touches the run
// in progress. Cancel gives the changes back.
Rectangle {
    id: root
    required property var parameters
    required property var headings
    required property string ref
    // what is wrong with each field, in words
    required property var problems
    required property bool queueable
    // why the channels of this set-up cannot go to a run, "" when they can
    required property string held
    // the values when the copy opened
    property var was: ({})
    readonly property alias paramsCard: params
    readonly property alias addButton: addButton
    readonly property alias cancelButton: cancelButton
    readonly property alias heldLine: heldLine
    readonly property alias confirmInSheetButton: confirmInSheetButton
    signal sheetRequested
    signal addRequested
    signal cancelRequested

    objectName: "nextRun"
    implicitHeight: column.implicitHeight + Theme.space4 * 2
    radius: Theme.radiusLarge
    color: Theme.warningSurface
    border.width: Theme.borderWidth
    border.color: Theme.warningLine
    Layout.fillWidth: true
    Layout.minimumWidth: 0

    ColumnLayout {
        id: column
        x: Theme.space4
        y: Theme.space4
        width: parent.width - Theme.space4 * 2
        spacing: Theme.space3

        RowLayout {
            spacing: Theme.space2
            Layout.fillWidth: true

            AppLabel {
                text: qsTr("＋ Next run")
                role: "name"
                color: Theme.warning
            }
            AppLabel {
                text: qsTr("a copy of this set-up")
                role: "muted"
                Layout.fillWidth: true
            }
            AppButton {
                id: cancelButton
                objectName: "nextCancelButton"
                text: qsTr("Cancel")
                variant: "quiet"
                small: true
                onClicked: root.cancelRequested()
            }
        }
        RunParametersCard {
            id: params
            editable: true
            padding: 0
            border.width: 0
            color: Theme.clear
            parameters: root.parameters
        headings: root.headings
        compact: true
            drawings: Run.drawings
            values: Run.values
            problems: root.problems
            was: root.was
            hidden: Run.hidden
            files: Run.files
            notes: Run.fieldNotes
            ref: root.ref + "\nnext" // lint-ok: a key, not shown
            onEdited: (name, value) => Run.setValue(name, value)
            onFileChosen: (name, url) => Run.chooseFile(name, url)
            onFileAgain: name => Run.readFileAgain(name)
        }
        AppLabel {
            id: heldLine
            objectName: "nextHeld"
            visible: root.held !== ""
            text: root.held
            color: Theme.warning
            wrap: true
            Layout.fillWidth: true
            Layout.preferredWidth: 0
        }
        // the card here is shut while the run goes: the sheet has it, with Confirm
        AppButton {
            id: confirmInSheetButton
            objectName: "nextConfirmButton"
            visible: root.held !== ""
            text: qsTr("Open the next-run sheet")
            small: true
            onClicked: root.sheetRequested()
        }
        AppButton {
            id: addButton
            objectName: "nextAddButton"
            text: qsTr("＋ Add to runs queue")
            variant: "accent"
            enabled: root.queueable && root.held === ""
            Layout.alignment: Qt.AlignRight
            onClicked: root.addRequested()
        }
    }
}
