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
    readonly property alias looseFields: looseFields
    readonly property alias looseDrawing: looseDrawing
    readonly property alias headingViews: headingViews
    readonly property alias defaultsButton: defaultsButton
    readonly property alias parametersCorner: corner
    readonly property int columns: width - Theme.space4 * 2 >= Theme.space7 * 5 ? 2 : 1
    // The names a `when` hides: their fields stay made (focus and caret are not lost when another
    // field swaps them) but are not visible, so the layout leaves no gap.
    readonly property var hiddenNames: Array.from(root.hidden ?? [])
    readonly property var loose: root.parameters.filter(p => (p.heading ?? "") === "")
    readonly property var sections: root.headings
        .map(g => ({ heading: g, members: root.parameters.filter(p => p.heading === g.name) }))
        .filter(s => s.members.length > 0)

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
    // a choice drawn as a row of segments (`ParamInput.segments` is the most it draws so)
    function segmented(param): bool {
        return param.kind === "choice" && param.choices.length <= 4
    }
    // The width a segmented choice takes: the widest row of fields of the form (one column of headings), never
    // narrower than its own buttons (each as wide as its text, on one line) and never wider than the card.
    // Side by side with another heading, it fills its column less a margin instead (the heading only pairs
    // when its buttons fit there).
    function buttonsWidth(param): real {
        const widest = Math.max(...param.choices.map((choice, at) => segmentFont.advanceWidth(String(param.choiceLabels?.[at] ?? choice))))
        const buttons = param.choices.length * Math.max(Theme.controlHeight * 2, Math.ceil(widest) + Theme.space3 * 2) + Theme.focusWidth * 2 + 2
        return buttons
    }
    function choiceWidth(param): real {
        const column = root.columnOf(param.heading ?? "")
        if (column > 0)
            return column - Theme.space3
        return Math.min(root.width - root.padding * 2, Math.max(root.buttonsWidth(param), root.widestRow))
    }
    // a field that has the row of its grid to itself: a file, a multi-select, a segmented choice beside other fields
    function takesRow(param): bool {
        return param.kind === "file" || param.kind === "multi" || (root.compact && root.segmented(param))
    }
    // width of the fields of a heading on one row; a choice drawn as buttons has a row of its own, its buttons and margin wide
    function naturalWidth(members, extra: int): real {
        const choices = members.filter(p => root.segmented(p) && !root.hiddenNames.includes(p.name)).map(p => root.buttonsWidth(p) + Theme.space3)
        return Math.max(root.rowWidth(members, extra), ...choices)
    }
    // Where each heading goes (`places`, by section index: grid row and column, columns spanned, width of its
    // column when it shares a row) and the rows with two (`pairs`: grid row of each). Headings keep their order;
    // one shares a row with the next when each one's natural width fits in half the row, at most two a row.
    readonly property var layoutPlan: {
        const room = root.width - root.padding * 2
        const half = (room - Theme.headingGap) / 2
        const shown = root.sections.map((section, at) => at).filter(at => root.sections[at].members.some(p => !root.hiddenNames.includes(p.name)))
        const fits = at => root.compact && root.naturalWidth(root.sections[at].members, root.drawingCells(root.sections[at].heading.name)) <= half
        const places = []
        const pairs = []
        let row = 0
        for (let i = 0; i < shown.length; i++, row += 2) {
            if (i + 1 < shown.length && fits(shown[i]) && fits(shown[i + 1])) {
                places[shown[i]] = { row: row, column: 0, span: 1, width: half }
                places[shown[i + 1]] = { row: row, column: 2, span: 1, width: half }
                pairs.push(row)
                i++
            } else {
                places[shown[i]] = { row: row, column: 0, span: 3, width: 0 }
            }
        }
        return { places: places, pairs: pairs, rules: Math.max(0, row / 2 - 1) }
    }
    // The width of the column the heading named `heading` shares a row in (0 when it has a row of its own)
    function columnOf(heading): real {
        return root.layoutPlan.places[root.sections.findIndex(s => s.heading.name === heading)]?.width ?? 0
    }
    // the fields of a grid on one row (the segmented choices left out), side by side with the drawing that ends a row
    function rowWidth(members, extra: int): real {
        const widths = members.filter(p => !root.hiddenNames.includes(p.name) && !root.takesRow(p)).map(p => root.fieldWidth(p))
        if (extra > 0)
            widths.push(Theme.space7 * 3)
        return widths.reduce((sum, width) => sum + width, 0) + Theme.space3 * Math.max(0, widths.length - 1)
    }
    // the widest row the grids of the form make
    readonly property real widestRow: Math.max(root.gridOf(root.loose, root.drawingCells("")).width, ...root.sections.map(section => root.gridOf(section.members, root.drawingCells(section.heading.name)).width))
    // the author's paths of a heading (the loose fields: ""), in the accent colour
    function pathsOf(heading): var {
        return (root.drawings[heading] ?? []).map(path => ({ levels: path.levels, color: Theme.accent, dashed: path.dashed }))
    }
    // 1 when a drawing ends the row of the fields of a heading (a cell wide), else 0
    function drawingCells(heading): int {
        return root.compact && (root.drawings[heading] ?? []).length > 0 ? 1 : 0
    }
    // width of a field beside others: a number as wide as its label needs (one line), from `compactFieldWidth` to `compactFieldMaxWidth`
    function fieldWidth(param): real {
        const label = Math.ceil(labelFont.advanceWidth(param.label ?? ""))
        if (param.kind === "switch")
            return Math.max(Theme.compactFieldWidth, Theme.space6 + Theme.space2 + label)
        if (root.segmented(param))
            return root.choiceWidth(param)
        if (param.kind !== "number" && param.kind !== "integer")
            return Theme.compactFieldWidth
        // a slider sits beside the field
        return Math.min(Theme.compactFieldMaxWidth, Math.max(Theme.compactFieldWidth, label)) + ((param.slider ?? "") !== "" ? Theme.space3 + Theme.sliderWidth : 0)
    }
    FontMetrics {
        id: segmentFont
        font.family: Theme.fontFamily
        font.pixelSize: Theme.textDetail
        font.weight: Theme.weightBold
    }
    FontMetrics {
        id: labelFont
        font.family: Theme.fontFamily
        font.pixelSize: Theme.textBody
        font.weight: Theme.weightRegular
    }
    // the columns of the grid of `members` and the width of its row: all on one row while they fit, each column as
    // wide as its widest field (`extra`: a drawing ends the row); a field that takes the row is left out
    function gridOf(members, extra: int): var {
        if (!root.compact)
            return { columns: root.columns, width: 0 }
        const widths = members.filter(p => !root.hiddenNames.includes(p.name) && !root.takesRow(p)).map(p => root.fieldWidth(p))
        if (extra > 0)
            widths.push(Theme.space7 * 3)
        const column = root.columnOf(members[0]?.heading ?? "")
        const room = column > 0 ? column : root.width - root.padding * 2
        for (let count = Math.max(1, widths.length); count > 1; count--) {
            const columns = Array.from({ length: count }, (_, at) => Math.max(...widths.filter((_, index) => index % count === at)))
            const width = columns.reduce((sum, width) => sum + width, 0) + Theme.space3 * (count - 1)
            if (width <= room)
                return { columns: count, width: width }
        }
        return { columns: 1, width: Math.max(0, ...widths) }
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
    onParametersChanged: root.openWrong(true)
    onHeadingsChanged: root.openWrong(true)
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
    // parameters without a heading, as they were declared; then each heading under its heading
    GridLayout {
        columns: root.gridOf(root.loose, root.drawingCells("")).columns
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
        RunPlanDrawing {
            id: looseDrawing
            objectName: "looseDrawing"
            visible: root.drawingCells("") > 0
            paths: root.pathsOf("")
            implicitWidth: Theme.space7 * 3
            implicitHeight: Theme.controlHeight
            Layout.alignment: Qt.AlignBottom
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
    // the headings: one to a row, or two side by side (see `layoutPlan`), a hairline between the two columns
    // and a dashed rule between rows
    GridLayout {
        columns: 3
        columnSpacing: 0
        rowSpacing: Theme.space3
        Layout.fillWidth: true
        Layout.minimumWidth: 0

        Repeater {
            id: headingViews
            model: root.sections

            ColumnLayout {
                id: section

                required property var modelData
                required property int index
                readonly property bool open: root.isOpen(section.modelData.heading)
                // the author's drawing of this heading, small, beside its fields
                readonly property bool drawn: root.drawingCells(section.modelData.heading.name) > 0
                readonly property alias fields: memberFields
                readonly property alias heading: runHeading.heading
                readonly property alias headingRow: runHeading
                readonly property alias drawing: headingDrawing

                // a heading whose fields a `when` all hides is not drawn
                visible: section.modelData.members.some(p => !root.hiddenNames.includes(p.name))

                spacing: Theme.space3
                Layout.row: root.layoutPlan.places[section.index]?.row ?? 0
                Layout.column: root.layoutPlan.places[section.index]?.column ?? 0
                Layout.columnSpan: root.layoutPlan.places[section.index]?.span ?? 3
                Layout.alignment: Qt.AlignTop | Qt.AlignLeft
                Layout.fillWidth: true
                Layout.minimumWidth: 0
                Layout.preferredWidth: root.layoutPlan.places[section.index]?.width ?? -1

                RunHeading {
                id: runHeading
                    label: section.modelData.heading.label
                    open: section.open
                    onFoldAsked: root.fold(section.modelData.heading)
                }
                GridLayout {
                    columns: root.gridOf(section.modelData.members, section.drawn ? 1 : 0).columns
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
                        id: headingDrawing
                        objectName: "headingDrawing"
                        visible: section.drawn
                        paths: root.pathsOf(section.modelData.heading.name)
                        implicitWidth: Theme.space7 * 3
                        implicitHeight: Theme.controlHeight
                        Layout.alignment: Qt.AlignBottom
                    }
                }
                AppLabel {
                    objectName: "headingHelp"
                    visible: section.open && text !== ""
                    text: root.helpOf(section.modelData.members)
                    role: "small"
                    wrap: true
                    Layout.fillWidth: true
                    Layout.preferredWidth: 0
                }
            }
        }
        Repeater {
            model: root.layoutPlan.pairs

            Item {
                required property int modelData
                objectName: "headingDivider"
                implicitWidth: Theme.headingGap
                Layout.row: modelData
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
            model: root.layoutPlan.rules

            AppDashedRule {
                required property int index
                Layout.row: index * 2 + 1
                Layout.column: 0
                Layout.columnSpan: 3
            }
        }
    }
    Component {
        id: paramDelegate

        RunParameter {
            required property var modelData

            param: modelData
            visible: !root.hiddenNames.includes(modelData.name)
            span: root.takesRow(modelData) ? Math.max(1, (parent as GridLayout)?.columns ?? 1) : 1
            sideBySide: root.compact
            fieldWidth: root.fieldWidth(modelData)
            nameless: root.isHeading(modelData)
            compact: root.compact && ["number", "integer", "switch"].includes(modelData.kind) // lint-ok: field kinds, not shown
            held: root.values[modelData.name]
            problem: root.problems[modelData.name] ?? ""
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
