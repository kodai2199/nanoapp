pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Layouts
import NanoApp.Theme
import NanoApp.Controls

// The parameters of a run, each as it ran (or, with `editable`, as a form lets them be changed: step 9).
// `parameters`: a list of `{name, label, value, unit, text}`. `locked` shows them read-only while a run goes.
Rectangle {
    id: root
    objectName: "runParametersCard"

    property string title: qsTr("Parameters")
    property string cornerText
    property var parameters: []
    property bool editable: false
    property bool locked: false
    // editable: what each field holds, by name (text; a switch holds true or false), and why a field is wrong
    // (a sentence by name; none when right).
    property var values: ({})
    property var problems: ({})
// editable: the declared groups (`Run.experiment.groups`: `{name, label, folded}`), the names a `when`
// hides (`Run.hidden`), a file parameter's chosen file by name (`Run.files`), and the experiment's ref
// (a group's fold is remembered for it).
property var groups: []
property var hidden: []
property var files: ({})
property string ref
    // A field was changed (an editable card): the parameter's name and the text typed.
    signal valueEdited(string name, string text)
    // a switch was turned.
    signal switchEdited(string name, bool on)
    // "Defaults" in the corner of an editable card.
    signal defaultsClicked
    // "Choose..." accepted a file for the parameter: its name and the URL the dialog gave.
    signal fileChosen(string name, string url)
    // "Read again" on a file that changed on disk.
    signal fileAgain(string name)

    // A group's fold is view state, kept per experiment while the app runs: `"<ref>\n<group>"` -> open.
    // A group not in it is as declared.
    property var folds: ({})
    readonly property int columns: column.width >= Theme.space7 * 5 ? 2 : 1
    // The names a `when` hides: their fields stay made (focus and caret are not lost when another
    // field swaps them) but are not visible, so the layout leaves no gap.
    readonly property var hiddenNames: Array.from(root.hidden ?? [])
    readonly property var loose: root.parameters.filter(p => (p.group ?? "") === "")
    readonly property var sections: root.groups
        .map(g => ({ group: g, members: root.parameters.filter(p => p.group === g.name) }))
        .filter(s => s.members.length > 0)

    function foldKey(group): string {
        return root.ref + "\n" + group.name
    }
    function isOpen(group): bool {
        const key = root.foldKey(group)
        return key in root.folds ? root.folds[key] : !group.folded
    }
    function setOpen(group, open: bool): void {
        const next = Object.assign({}, root.folds)
        next[root.foldKey(group)] = open
        root.folds = next
    }
    function fold(group): void {
        root.setOpen(group, !root.isOpen(group))
    }
    // The fields that were wrong when the groups were last looked at.
    property var knownWrong: []
    // A folded group opens when a field in it turns wrong (the set of wrong fields gains a member), so the
    // reason is seen; a group the person folded again stays folded while the same fields stay wrong.
    function openWrong(fresh: bool): void {
        const wrong = root.problems ?? ({})
        const names = Object.keys(wrong).filter(name => (wrong[name] ?? "") !== "")
        const known = fresh ? [] : root.knownWrong
        root.knownWrong = names
        for (const section of Array.from(root.sections ?? [])) {
            if (root.isOpen(section.group))
                continue
            if (section.members.some(p => names.includes(p.name) && !known.includes(p.name)))
                root.setOpen(section.group, true)
        }
    }
    onProblemsChanged: root.openWrong(false)
    onParametersChanged: root.openWrong(true)
    onGroupsChanged: root.openWrong(true)
    onRefChanged: root.openWrong(true)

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

        RowLayout {
            spacing: Theme.space2
            Layout.fillWidth: true

            AppLabel {
                text: root.title
                role: "name"
                elide: Text.ElideRight
                Layout.fillWidth: !corner.visible
                Layout.minimumWidth: 0
            }
            AppButton {
                objectName: "defaultsButton"
                visible: root.editable && !root.locked
                text: qsTr("Defaults")
                variant: "quiet"
                small: true
                onClicked: root.defaultsClicked()
            }
            // takes the room the title leaves, text to the right edge
            AppLabel {
                id: corner
                objectName: "parametersCorner"
                visible: root.cornerText !== "" && (!root.editable || root.locked)
                text: root.cornerText
                role: "muted"
                elide: Text.ElideLeft
                horizontalAlignment: Text.AlignRight
                Layout.fillWidth: true
                Layout.minimumWidth: 0
            }
        }
        // parameters without a group, as they were declared; then each group under its heading
        GridLayout {
            columns: root.columns
            columnSpacing: Theme.space3
            rowSpacing: Theme.space3
            uniformCellWidths: true
            Layout.fillWidth: true
            visible: root.loose.some(p => !root.hiddenNames.includes(p.name))

            Repeater {
                model: root.loose
                delegate: paramDelegate
            }
        }
        Repeater {
            model: root.sections

            ColumnLayout {
                id: section

                required property var modelData
                readonly property bool open: root.isOpen(section.modelData.group)

                // a group whose fields a `when` all hides is not drawn
                visible: section.modelData.members.some(p => !root.hiddenNames.includes(p.name))

                objectName: "runGroup"
                spacing: Theme.space3
                Layout.fillWidth: true
                Layout.minimumWidth: 0

                RunGroupHeading {
                    label: section.modelData.group.label
                    open: section.open
                    onFoldAsked: root.fold(section.modelData.group)
                }
                GridLayout {
                    columns: root.columns
                    columnSpacing: Theme.space3
                    rowSpacing: Theme.space3
                    uniformCellWidths: true
                    visible: section.open
                    Layout.fillWidth: true

                    Repeater {
                        model: section.modelData.members
                        delegate: paramDelegate
                    }
                }
            }
        }
    }
    Component {
        id: paramDelegate

        RunParameter {
            required property var modelData

            param: modelData
            visible: !root.hiddenNames.includes(modelData.name)
            span: modelData.kind === "file" ? root.columns : 1
            held: root.values[modelData.name]
            problem: root.problems[modelData.name] ?? ""
            entry: root.files[modelData.name] ?? ({})
            editable: root.editable
            locked: root.locked
            onValueEdited: (name, text) => root.valueEdited(name, text)
            onSwitchEdited: (name, on) => root.switchEdited(name, on)
            onFileChosen: (name, url) => root.fileChosen(name, url)
            onFileAgain: name => root.fileAgain(name)
        }
    }
}
