pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Layouts
import NanoApp.Theme
import NanoApp.Controls

// The parameters of a run, each as it ran (or, with `editable`, as a form lets them be changed: step 9).
// `parameters`: a list of `{name, label, value, unit, text}`. `locked` shows them read-only while a run goes.
AppCard {
    id: root
    spacing: Theme.space3
    headed: false
    title: qsTr("Parameters")
    objectName: "runParametersCard"

    property string cornerText
    property var parameters: []
    property bool editable: false
    // the title row (title, Defaults, corner) shows; the experiment page draws its own
    property bool titled: true
    // an editable form's fields sit side by side, each its own width, and a switch reads "Off | label"
    property bool compact: false
    // `Run.plan`: its path is drawn beside the "sweep_back" switch
    property var plan: ({})
    property bool locked: false
    // editable: what each field holds, by name (text; a switch holds true or false), and why a field is wrong
    // (a sentence by name; none when right).
    property var values: ({})
    // an editable copy: what each field held when it opened (`was` is said beside a field that changed)
    property var was: ({})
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
    readonly property alias looseFields: looseFields
    readonly property alias groupViews: groupViews
    readonly property alias defaultsButton: defaultsButton
    readonly property alias parametersCorner: corner
    readonly property int columns: width - Theme.space4 * 2 >= Theme.space7 * 5 ? 2 : 1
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
    // how many columns a grid of `members` has: all one row while they fit, each its own width
    function columnsFor(members, extra: int): int {
        if (!root.compact)
            return root.columns
        const fit = Math.max(1, Math.floor((root.width - root.padding * 2 + Theme.space3) / (Theme.compactFieldWidth + Theme.space3)))
        return Math.max(1, Math.min(fit, members.filter(p => !root.hiddenNames.includes(p.name)).length + extra))
    }
    // the levels of the role a run sweeps (the one with most values), for the small drawing
    readonly property var sweptLevels: ExperimentWords.planPaths(root.plan).find(item => item.swept)?.levels ?? []
    // what the fields beside each other say (their help), as one line under them
    function helpOf(members): string {
        return members.filter(p => root.compact && p.kind !== "text" && p.kind !== "choice" && p.kind !== "file" && !root.hiddenNames.includes(p.name))
            .map(p => p.help ?? "").filter(text => text !== "").join(" ")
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



    RowLayout {
        visible: root.titled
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
            id: defaultsButton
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
        columns: root.columnsFor(root.loose, 0)
        columnSpacing: Theme.space3
        rowSpacing: Theme.space3
        uniformCellWidths: !root.compact
        Layout.fillWidth: true
        visible: root.loose.some(p => !root.hiddenNames.includes(p.name))

        Repeater {
            id: looseFields
            model: root.loose
            delegate: paramDelegate
        }
    }
    AppLabel {
        objectName: "looseHelp"
        visible: text !== ""
        text: root.helpOf(root.loose)
        role: "small"
        wrap: true
        Layout.fillWidth: true
        Layout.preferredWidth: 0
    }
    Repeater {
        id: groupViews
        model: root.sections

        ColumnLayout {
            id: section

            required property var modelData
            required property int index
            readonly property bool open: root.isOpen(section.modelData.group)
            // the path of a sweep and back, small, beside the switch that asks for it
            readonly property bool drawn: root.compact && root.sweptLevels.length > 0 && section.modelData.members.some(p => p.name === "sweep_back")
            readonly property alias fields: memberFields
            readonly property alias heading: groupHeading.heading
            readonly property alias headingRow: groupHeading

            // a group whose fields a `when` all hides is not drawn
            visible: section.modelData.members.some(p => !root.hiddenNames.includes(p.name))

            spacing: Theme.space3
            Layout.fillWidth: true
            Layout.minimumWidth: 0

            RunGroupHeading {
            id: groupHeading
                label: section.modelData.group.label
                open: section.open
                onFoldAsked: root.fold(section.modelData.group)
            }
            GridLayout {
                columns: root.columnsFor(section.modelData.members, section.drawn ? 1 : 0)
                columnSpacing: Theme.space3
                rowSpacing: Theme.space3
                uniformCellWidths: !root.compact
                visible: section.open
                Layout.fillWidth: true

                Repeater {
                    id: memberFields
                    model: section.modelData.members
                    delegate: paramDelegate
                }
                RunPlanDrawing {
                    objectName: "sweepDrawing"
                    visible: section.drawn
                    paths: [{ levels: root.sweptLevels, color: Theme.accent, dashed: false }]
                    implicitWidth: Theme.space7 * 3
                    implicitHeight: Theme.controlHeight
                    Layout.alignment: Qt.AlignBottom
                }
            }
            AppLabel {
                objectName: "groupHelp"
                visible: section.open && text !== ""
                text: root.helpOf(section.modelData.members)
                role: "small"
                wrap: true
                Layout.fillWidth: true
                Layout.preferredWidth: 0
            }
            AppDashedRule {
                visible: section.index < root.sections.length - 1
            }
        }
    }
    Component {
        id: paramDelegate

        RunParameter {
            required property var modelData

            param: modelData
            visible: !root.hiddenNames.includes(modelData.name)
            span: modelData.kind === "file" ? Math.max(1, (parent as GridLayout)?.columns ?? 1) : 1
            asChoice: root.compact
            compact: root.compact && ["number", "integer", "switch"].includes(modelData.kind) // lint-ok: field kinds, not shown
            held: root.values[modelData.name]
            problem: root.problems[modelData.name] ?? ""
            was: modelData.name in root.was && String(root.was[modelData.name]) !== String(root.values[modelData.name]) ? String(root.was[modelData.name]) : ""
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
