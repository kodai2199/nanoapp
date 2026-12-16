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
// editable: the declared headings (`Run.experiment.headings`: `{name, label, folded}`), the names a `when`
// hides (`Run.hidden`), a file parameter's chosen file by name (`Run.files`), and the experiment's ref
// (a heading's fold is remembered for it).
property var headings: []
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

    // A heading's fold is view state, kept per experiment while the app runs: `"<ref>\n<heading>"` -> open.
    // A heading not in it is as declared.
    property var folds: ({})
    readonly property alias looseFields: looseFields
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
    // a choice drawn as a row of segments (`RunParameter.segments` is the most it draws so)
    function segmented(param): bool {
        return param.kind === "choice" && param.choices.length <= 4
    }
    // The width a segmented choice takes: the widest row of fields of the form (one column of headings), never
    // narrower than its own buttons (each as wide as its text, on one line) and never wider than the card.
    // A two-column arrangement of the form gives the column width less its margin here instead.
    function choiceWidth(param): real {
        const widest = Math.max(...param.choices.map((choice, at) => segmentFont.advanceWidth(String(param.choiceLabels?.[at] ?? choice))))
        const buttons = param.choices.length * Math.max(Theme.controlHeight * 2, Math.ceil(widest) + Theme.space3 * 2) + Theme.focusWidth * 2 + 2
        return Math.min(root.width - root.padding * 2, Math.max(buttons, root.widestRow))
    }
    // the fields of a grid on one row (the segmented choices left out), side by side with the drawing that ends a row
    function rowWidth(members, extra: int): real {
        const widths = members.filter(p => !root.hiddenNames.includes(p.name) && !root.segmented(p)).map(p => root.fieldWidth(p))
        if (extra > 0)
            widths.push(Theme.space7 * 3)
        return widths.reduce((sum, width) => sum + width, 0) + Theme.space3 * Math.max(0, widths.length - 1)
    }
    // the widest such row of the form
    readonly property real widestRow: Math.max(root.rowWidth(root.loose, 0), ...root.sections.map(section => root.rowWidth(section.members, root.drawsPath(section.members) ? 1 : 0)))
    // the path drawing sits beside the "sweep_back" switch
    function drawsPath(members): bool {
        return root.compact && root.sweptLevels.length > 0 && members.some(p => p.name === "sweep_back")
    }
    // width of a field beside others: a number as wide as its label needs (one line), from `compactFieldWidth` to `compactFieldMaxWidth`
    function fieldWidth(param): real {
        if (param.kind === "switch")
            return Theme.compactFieldWidth * 2
        if (root.segmented(param))
            return root.choiceWidth(param)
        if (param.kind !== "number" && param.kind !== "integer")
            return Theme.compactFieldWidth
        return Math.min(Theme.compactFieldMaxWidth, Math.max(Theme.compactFieldWidth, Math.ceil(labelFont.advanceWidth(param.label ?? ""))))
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
    // how many columns a grid of `members` has: all one row while they fit, each its own width (a column is as wide
    // as its widest field; `extra` is the drawing that ends a row)
    function columnsFor(members, extra: int): int {
        if (!root.compact)
            return root.columns
        const widths = members.filter(p => !root.hiddenNames.includes(p.name)).map(p => root.fieldWidth(p))
        if (extra > 0)
            widths.push(Theme.space7 * 3)
        const room = root.width - root.padding * 2
        for (let count = Math.max(1, widths.length); count > 1; count--) {
            const columns = Array.from({ length: count }, (_, at) => Math.max(...widths.filter((_, index) => index % count === at)))
            if (columns.reduce((sum, width) => sum + width, 0) + Theme.space3 * (count - 1) <= room)
                return count
        }
        return 1
    }
    // the levels of the role a run sweeps (the one with most values), for the small drawing
    readonly property var sweptLevels: ExperimentWords.planPaths(root.plan).find(item => item.swept)?.levels ?? []
    // what the fields beside each other say (their help), as one line under them
    function helpOf(members): string {
        return members.filter(p => root.compact && p.kind !== "text" && p.kind !== "choice" && p.kind !== "file" && !root.hiddenNames.includes(p.name))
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
        id: headingViews
        model: root.sections

        ColumnLayout {
            id: section

            required property var modelData
            required property int index
            readonly property bool open: root.isOpen(section.modelData.heading)
            // the path of a sweep and back, small, beside the switch that asks for it
            readonly property bool drawn: root.drawsPath(section.modelData.members)
            readonly property alias fields: memberFields
            readonly property alias heading: runHeading.heading
            readonly property alias headingRow: runHeading

            // a heading whose fields a `when` all hides is not drawn
            visible: section.modelData.members.some(p => !root.hiddenNames.includes(p.name))

            spacing: Theme.space3
            Layout.fillWidth: true
            Layout.minimumWidth: 0

            RunHeading {
            id: runHeading
                label: section.modelData.heading.label
                open: section.open
                onFoldAsked: root.fold(section.modelData.heading)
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
                objectName: "headingHelp"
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
            fieldWidth: root.fieldWidth(modelData)
            nameless: root.isHeading(modelData)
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
