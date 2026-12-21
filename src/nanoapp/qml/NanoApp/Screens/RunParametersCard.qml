pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Layouts
import NanoApp.Theme
import NanoApp.Controls
import NanoApp.Bridge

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
    // an editable form's fields sit side by side, each its own width
    property bool compact: false
    // `Run.drawings`: the author's paths by heading name ("" for the fields with no heading), drawn beside their fields
    property var drawings: ({})
    property bool locked: false
    // editable: what each field holds, by name (text; a switch holds true or false), and why a field is wrong
    // (a sentence by name; none when right).
    property var values: ({})
    // an editable copy: what each field held when it opened (`was` is said beside a field that changed)
    property var was: ({})
    property var problems: ({})
    // the notes under fields by name (`Run.fieldNotes`): text, in the app's language
    property var notes: ({})
// editable: the declared headings (`Run.experiment.headings`: `{name, label, folded}`), the names a `when`
// hides (`Run.hidden`), a file parameter's chosen file by name (`Run.files`), and the experiment's ref
// (a heading's fold is remembered for it).
property var headings: []
property var hidden: []
property var files: ({})
property string ref
    // A field was changed (an editable card): the parameter's name and what it now holds (text; true or false for a switch; the ticked options of a multi-select).
    signal edited(string name, var value)
    // "Defaults" in the corner of an editable card.
    signal defaultsClicked
    // "Choose..." accepted a file for the parameter: its name and the URL the dialog gave.
    signal fileChosen(string name, string url)
    // "Read again" on a file that changed on disk.
    signal fileAgain(string name)

    // A heading's fold is view state, kept per experiment while the app runs: `"<ref>\n<heading>"` -> open.
    // A heading not in it is as declared.
    property var folds: ({})
    // the fields and the drawing of the fields with no heading (set when their section is made)
    property var looseView
    readonly property Repeater looseFields: root.looseView?.fields ?? null
    readonly property Item looseDrawing: root.looseView?.drawing ?? null
    readonly property alias headingViews: headingViews
    readonly property alias defaultsButton: defaultsButton
    readonly property alias parametersCorner: corner
    readonly property int columns: width - Theme.space4 * 2 >= Theme.space7 * 5 ? 2 : 1
    // The names a `when` hides: their fields stay made (focus and caret are not lost when another
    // field swaps them) but are not visible, so the layout leaves no gap.
    readonly property var hiddenNames: Array.from(root.hidden ?? [])
    function looseOf(parameters): var {
        return parameters.filter(p => (p.heading ?? "") === "")
    }
    function sectionsOf(parameters, headings): var {
        return headings.map(g => ({ heading: g, members: parameters.filter(p => p.heading === g.name) })).filter(s => s.members.length > 0)
    }
    // The parameters by name, and the names each heading holds. The delegates are keyed by name: `layout`
    // is a new array only when a name or a heading changes, so an answer that only changes a field's choices
    // or value (a file read) reaches the field it already has, with its focus.
    readonly property var byName: root.parameters.reduce((found, p) => Object.assign(found, { [p.name]: p }), {})
    property var layout: ({ loose: [], sections: [] })
    property string layoutKey
    function relayout(): void {
        const key = JSON.stringify([root.parameters.map(p => [p.name, p.heading ?? ""]), root.headings])
        if (key === root.layoutKey)
            return
        root.layoutKey = key
        root.layout = {
            loose: [{ heading: { name: "", label: "" }, members: root.looseOf(root.parameters) }],
            sections: root.sectionsOf(root.parameters, root.headings)
        }
    }
    readonly property var loose: root.looseOf(root.parameters)
    readonly property var sections: root.sectionsOf(root.parameters, root.headings)
    function foldKey(heading): string {
        return root.ref + "\n" + heading.name
    }
    function isOpen(heading): bool {
        const key = root.foldKey(heading)
        return key in root.folds ? root.folds[key] : !heading.folded
    }
    function setOpen(heading, open: bool): void {
        const next = Object.assign({}, root.folds)
        next[root.foldKey(heading)] = open
        root.folds = next
    }
    // a field labelled as its heading's heading (ignoring case and spaces) says it already: no label line of its own
    function isHeading(param): bool {
        const heading = root.headings.find(g => g.name === param.heading)
        return heading !== undefined && String(heading.label ?? "").trim().toLowerCase() === String(param.label ?? "").trim().toLowerCase()
    }
    // the author's paths of a heading (the loose fields: ""), in the accent colour
    function pathsOf(heading): var {
        return (root.drawings[heading] ?? []).map(path => ({ levels: path.levels, color: Theme.accent, dashed: path.dashed }))
    }
    // The plan of a compact form (`Run.formLayout`): the headings in rows, each with its lines. It follows the card's
    // width and what the bridge reads for it, named in `follows` (the hidden names, the drawings, the parameters).
    function planFor(width: int, ...follows): var {
        return Run.formLayout(width)
    }
    readonly property var plan: root.compact ? root.planFor(Math.max(0, Math.floor(root.width - root.padding * 2)), root.hidden, root.drawings, root.parameters) : ({ rows: [] })
    // the plan of each heading, by name
    readonly property var planOf: {
        const found = {}
        for (const row of root.plan.rows)
            for (const heading of row)
                found[heading.name] = heading
        return found
    }
    // The names of the headings in each grid row: the plan's, else one to a row (the loose fields first).
    readonly property var rows: root.compact ? root.plan.rows.map(row => row.map(h => h.name))
        : [{ heading: { name: "" }, members: root.loose }, ...root.sections].filter(s => s.members.some(p => !root.hiddenNames.includes(p.name))).map(s => [s.heading.name])
    // Where each heading goes (by name): grid row and column, and the columns it spans (3: the row; 1: half of it).
    readonly property var places: {
        const found = {}
        root.rows.forEach((names, row) => names.forEach((name, at) => { found[name] = { row: row * 2, column: at * 2, span: names.length > 1 ? 1 : 3 } }))
        return found
    }
    // what the fields beside each other say (their help), as one line under them
    function helpOf(members): string {
        return members.filter(p => root.compact && p.kind !== "text" && p.kind !== "choice" && p.kind !== "multi" && p.kind !== "file" && !root.hiddenNames.includes(p.name))
            .map(p => p.help ?? "").filter(text => text !== "").join(" ")
    }
    function fold(heading): void {
        root.setOpen(heading, !root.isOpen(heading))
    }
    // The fields that were wrong when the headings were last looked at.
    property var knownWrong: []
    // A folded heading opens when a field in it turns wrong (the set of wrong fields gains a member), so the
    // reason is seen; a heading the person folded again stays folded while the same fields stay wrong.
    function openWrong(fresh: bool): void {
        const wrong = root.problems ?? ({})
        const names = Object.keys(wrong).filter(name => (wrong[name] ?? "") !== "")
        const known = fresh ? [] : root.knownWrong
        root.knownWrong = names
        for (const section of Array.from(root.sections ?? [])) {
            if (root.isOpen(section.heading))
                continue
            if (section.members.some(p => names.includes(p.name) && !known.includes(p.name)))
                root.setOpen(section.heading, true)
        }
    }
    onProblemsChanged: root.openWrong(false)
    onParametersChanged: { root.relayout(); root.openWrong(true) }
    onHeadingsChanged: { root.relayout(); root.openWrong(true) }
    Component.onCompleted: root.relayout()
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
    // the fields with no heading, then each heading: one to a row, or two side by side (`rows`), a hairline between the
    // two and a dashed rule between rows
    GridLayout {
        columns: 3
        columnSpacing: 0
        rowSpacing: Theme.space3
        Layout.fillWidth: true
        Layout.minimumWidth: 0

        Repeater {
            model: root.layout.loose
            delegate: sectionDelegate
            onItemAdded: (index, item) => root.looseView = item
        }
        Repeater {
            id: headingViews
            model: root.layout.sections
            delegate: sectionDelegate
        }
        Repeater {
            model: root.rows.map((names, row) => names.length > 1 ? row : -1).filter(row => row >= 0)

            Item {
                required property int modelData
                objectName: "headingDivider"
                implicitWidth: Theme.space7
                Layout.row: modelData * 2
                Layout.column: 1
                Layout.fillHeight: true

                Rectangle {
                    width: Theme.borderWidth
                    height: parent.height
                    anchors.horizontalCenter: parent.horizontalCenter
                    color: Theme.divider
                }
            }
        }
        Repeater {
            model: Math.max(0, root.rows.length - 1)

            AppDashedRule {
                required property int index
                Layout.row: index * 2 + 1
                Layout.column: 0
                Layout.columnSpan: 3
            }
        }
    }
    // a heading (the loose fields: named ""): its title, then its fields (the plan's lines of a compact card)
    Component {
        id: sectionDelegate

        ColumnLayout {
            id: section

            required property var modelData
            readonly property string name: section.modelData.heading.name
        // the heading's parameters as they are now (the model's own are as they were when it was made)
        readonly property var current: section.modelData.members.map(p => root.byName[p.name]).filter(p => p !== undefined)
            readonly property bool open: section.name === "" || root.isOpen(section.modelData.heading)
            readonly property var place: root.places[section.name]
            readonly property Repeater fields: root.compact ? lines.fields : memberFields
            readonly property alias heading: runHeading.heading
            readonly property alias headingRow: runHeading
            // the author's drawing of this heading, small, beside its fields
            readonly property Item drawing: lines.drawn

            // a heading whose fields a `when` all hides is not drawn
            visible: section.current.some(p => !root.hiddenNames.includes(p.name))
            spacing: Theme.space3
            Layout.row: section.place?.row ?? 0
            Layout.column: section.place?.column ?? 0
            Layout.columnSpan: section.place?.span ?? 3
            Layout.alignment: Qt.AlignTop | Qt.AlignLeft
            Layout.fillWidth: true
            Layout.minimumWidth: 0
            Layout.preferredWidth: section.place?.span === 1 ? (root.width - root.padding * 2 - Theme.space7) / 2 : -1

            RunHeading {
                id: runHeading
                visible: section.name !== ""
                label: section.modelData.heading.label
                open: section.open
                onFoldAsked: root.fold(section.modelData.heading)
            }
            PlanLines {
                id: lines
                visible: root.compact && section.open
                plan: root.planOf[section.name] ?? ({ cells: 0, lines: [], drawing: null })
                members: root.compact ? section.modelData.members : []
                delegate: paramDelegate
                drawing: Component {
                    RunPlanDrawing {
                        objectName: section.name === "" ? "looseDrawing" : "headingDrawing"
                        paths: root.pathsOf(section.name)
                        thin: true
                        implicitWidth: Theme.cellWidth
                        implicitHeight: Theme.controlHeight
                    }
                }
            }
            GridLayout {
                columns: root.columns
                columnSpacing: Theme.space3
                rowSpacing: Theme.space3
                uniformCellWidths: true
                visible: !root.compact && section.open
                Layout.fillWidth: true

                Repeater {
                    id: memberFields
                    model: root.compact ? [] : section.modelData.members
                    delegate: paramDelegate
                }
            }
            AppLabel {
                objectName: section.name === "" ? "looseHelp" : "headingHelp"
                visible: section.open && text !== ""
                text: root.helpOf(section.current)
                role: "small"
                wrap: true
                Layout.fillWidth: true
                Layout.preferredWidth: 0
            }
        }
    }
    Component {
        id: paramDelegate

        RunParameter {
            required property var modelData

            param: root.byName[modelData.name] ?? modelData
            visible: !root.hiddenNames.includes(modelData.name)
            nameless: root.isHeading(param)
            compact: root.compact && ["number", "integer", "switch"].includes(param.kind) // lint-ok: field kinds, not shown
            held: root.values[modelData.name]
            problem: root.problems[modelData.name] ?? ""
            note: root.notes[modelData.name] ?? ""
            was: modelData.name in root.was && String(root.was[modelData.name]) !== String(root.values[modelData.name]) ? String(root.was[modelData.name]) : ""
            entry: root.files[modelData.name] ?? ({})
            editable: root.editable
            locked: root.locked
            onEdited: (name, value) => root.edited(name, value)
            onFileChosen: (name, url) => root.fileChosen(name, url)
            onFileAgain: name => root.fileAgain(name)
        }
    }
}
