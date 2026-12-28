pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Layouts
import NanoApp.Theme
import NanoApp.Controls
import NanoApp.Bridge
import NanoApp.Screens

// The set-up of the experiment `Run` has open: its parameters under their headings, About this run, what the run
// writes and what it will do. Edits go to `Run`. The experiment page hosts it in its second section, and the side
// sheet of the next run hosts it for the experiment chosen there.
ColumnLayout {
    id: root
    objectName: "experimentSetup"

    property var experiment: Run.experiment
    property var parameters: root.experiment.parameters ?? []
    property string ref: root.experiment.ref ?? ""
    // The run of this form goes: values are read-only (the notes stay editable).
    property bool formLocked: false
    // A run of this experiment goes, on its page: all shown here is what it was started with.
    property bool going: false
    // each bound on its own: one object of them all would rebind every field when any of them changes
    readonly property var picks: root.going ? Run.runForm.picks : Run.picks
    readonly property var plan: root.going ? Run.runPlan : Run.plan
    // The set-up of the next run (the "Next run" sheet): its notes are its own, never a run's.
    property bool nextRun: false
    // wrong field, in words
    readonly property var problemTexts: {
        const found = {}
        for (const name of Object.keys(root.going ? {} : Run.problems))
            found[name] = Messages.said(Run.problems[name])
        return found
    }

    readonly property alias paramsCard: paramsCard
    readonly property alias detailsCard: detailsCard
    readonly property alias writesLine: writesLine
    readonly property alias previewBox: previewBox
    readonly property alias previewCount: previewCount
    readonly property alias previewLines: previewLines
    readonly property alias previewDrawing: previewDrawing

    // the unit of a plan key's levels: the set reading of the pick's channel, or the parameter's unit ("" while unknown)
    function unitOf(key) {
        const at = ExperimentWords.planKey(key)
        const channel = (root.picks[at.role] ?? [])[at.index]?.channel
        if (channel === undefined)
            return Run.experiment.parameters?.find(item => item.name === key)?.unit ?? ""
        return (Instruments.readings[channel] ?? []).find(item => item.set)?.unit ?? ""
    }
    signal startRequested
    signal addRequested

    spacing: Theme.space3
    Layout.fillWidth: true
    Layout.preferredWidth: 0
    Layout.minimumWidth: 0

    RunParametersCard {
        id: paramsCard
        editable: true
        titled: false
        compact: true
        drawings: root.going ? Run.runDrawings : Run.drawings
        locked: root.formLocked
        cornerText: qsTr("Locked while measuring")
        padding: 0
        border.width: 0
        color: Theme.clear
        parameters: root.parameters
        values: root.going ? Run.runForm.values : Run.values
        problems: root.problemTexts
        headings: root.experiment.headings ?? []
        hidden: root.going ? Run.runForm.hidden : Run.hidden
        files: root.going ? Run.runForm.files : Run.files
        notes: root.going ? ({}) : Run.fieldNotes
        ref: root.ref
        onFileChosen: (name, url) => Run.chooseFile(name, url)
        onFileAgain: name => Run.readFileAgain(name)
        onEdited: (name, value) => Run.setValue(name, value)
        Layout.fillWidth: true
        Layout.preferredWidth: 0
        Layout.minimumWidth: 0
    }
    // What it will do: every level the run sets, in order, drawn (an experiment without a plan has none).
    Rectangle {
        id: previewBox
        objectName: "previewBox"
        visible: root.plan.levels !== undefined
        implicitHeight: previewColumn.implicitHeight + Theme.space3 * 2
        radius: Theme.radiusMedium
        color: Theme.surfaceSide
        border.width: Theme.borderWidth
        border.color: Theme.divider
        Layout.fillWidth: true
        Layout.preferredWidth: 0
        Layout.minimumWidth: 0

        ColumnLayout {
            id: previewColumn
            x: Theme.space3
            y: Theme.space3
            width: parent.width - Theme.space3 * 2
            spacing: Theme.space2

            AppLabel {
                text: qsTr("What it will do")
                role: "name"
            }
            AppLabel {
                id: previewCount
                objectName: "previewCount"
                text: ExperimentWords.planCount(root.plan)
                role: "muted"
                wrap: true
                Layout.fillWidth: true
                Layout.preferredWidth: 0
            }
            Repeater {
                id: previewLines
                model: Object.keys(root.plan.levels ?? ({}))

                AppLabel {
                    required property string modelData
                    objectName: "previewLine"
                    quantity: qsTr("%1 %2").arg(ExperimentWords.planName(modelData, Run.experiment))
                        .arg(ExperimentWords.planPath(root.plan.levels?.[modelData], root.unitOf(modelData)))
                    role: "small"
                    color: ExperimentWords.planPaths(root.plan).find(item => item.role === modelData)?.swept ? Theme.accentText : Theme.success
                    font.features: Theme.tabularDigits
                    wrap: true
                    Layout.fillWidth: true
                    Layout.preferredWidth: 0
                }
            }
            RunPlanDrawing {
                id: previewDrawing
                objectName: "previewDrawing"
                paths: ExperimentWords.planPaths(root.plan).map(item => ({ levels: item.levels, color: item.swept ? Theme.accent : Theme.success, dashed: !item.swept }))
                implicitHeight: Theme.space7 * 2
                Layout.fillWidth: true
            }
            AppLabel {
                text: qsTr("Every set level in order. It follows what you type.")
                role: "small"
                color: Theme.textMuted
                wrap: true
                Layout.fillWidth: true
                Layout.preferredWidth: 0
            }
        }
    }
    RunDetailsCard {
        id: detailsCard
        editable: true
        title: qsTr("About this run")
        help: qsTr("Saved with the run; editable later in Runs.")
        folderNote: qsTr("in this project, named with your parameters when the run starts")
        locked: root.formLocked
        cornerText: root.formLocked ? qsTr("· Notes stay editable") : qsTr("· optional")
        padding: 0
        border.width: 0
        color: Theme.clear
        name: root.going ? Run.runForm.name : Run.name
        sample: root.going ? Run.runForm.sample : Run.sample
        runKey: root.nextRun ? `next:${root.ref}\nnext:${root.ref}` : Run.notesRun === "" ? `form:${root.ref}\nform:${root.ref}` : (Run.notesRun.startsWith("starting:") ? Run.notesRun : Run.view.run) + "\n" + Run.notesRun // lint-ok: a key, not shown
        notes: root.nextRun ? Run.nextNotes : Run.notes
        unsaved: !root.nextRun && (Runs.heldNotes[Run.notesRun]?.refused ?? false)
        folderName: Run.folderName
        onNameEdited: text => Run.setName(text)
        onSampleEdited: text => Run.setSample(text)
        onNotesCommitted: (folder, text, over) => Run.setNotes(folder, text, over)
        onStartRequested: root.startRequested()
        onAddRequested: root.addRequested()
        Layout.fillWidth: true
        Layout.preferredWidth: 0
        Layout.minimumWidth: 0
    }
    // what the run writes: the columns of its layout
    AppLabel {
        id: writesLine
        objectName: "writesLine"
        visible: Run.columns.length > 0
        quantity: ExperimentWords.writes(Run.columns)
        role: "detail"
        wrap: true
        Layout.fillWidth: true
        Layout.preferredWidth: 0
    }
}
