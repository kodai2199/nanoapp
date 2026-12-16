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
    // wrong field, in words
    readonly property var problemTexts: {
        const found = {}
        for (const name of Object.keys(Run.problems))
            found[name] = Messages.said(Run.problems[name])
        return found
    }
    readonly property var roles: root.experiment.roles ?? []

    readonly property alias paramsCard: paramsCard
    readonly property alias detailsCard: detailsCard
    readonly property alias writesLine: writesLine
    readonly property alias previewBox: previewBox
    readonly property alias previewCount: previewCount
    readonly property alias previewLines: previewLines
    readonly property alias previewDrawing: previewDrawing
    // the parameters left of the preview while the room allows, else the preview under them
    readonly property bool wide: root.width >= Theme.runRoomyWidth + Theme.space6

    // unit a role sets its channel in (the set reading's, "" while unknown)
    function unitOf(role) {
        const channel = (Run.picks[role] ?? [])[0]?.channel ?? ""
        return (Instruments.readings[channel] ?? []).find(item => item.set)?.unit ?? ""
    }
    signal startRequested
    signal addRequested

    spacing: Theme.space3
    Layout.fillWidth: true
    Layout.preferredWidth: 0
    Layout.minimumWidth: 0

    GridLayout {
        columns: root.wide ? 2 : 1
        columnSpacing: Theme.space5
        rowSpacing: Theme.space4
        Layout.fillWidth: true
        Layout.minimumWidth: 0

        ColumnLayout {
            spacing: Theme.space4
            Layout.fillWidth: true
            Layout.preferredWidth: 0
            Layout.minimumWidth: 0
            Layout.alignment: Qt.AlignTop

            RunParametersCard {
                id: paramsCard
                editable: true
                titled: false
                compact: true
                plan: Run.plan
                locked: root.formLocked
                cornerText: qsTr("Locked while measuring")
                padding: 0
                border.width: 0
                color: Theme.clear
                parameters: root.parameters
                values: Run.values
                problems: root.problemTexts
                groups: root.experiment.groups ?? []
                hidden: Run.hidden
                files: Run.files
                ref: root.ref
                onFileChosen: (name, url) => Run.chooseFile(name, url)
                onFileAgain: name => Run.readFileAgain(name)
                onValueEdited: (name, text) => Run.setValue(name, text)
                onSwitchEdited: (name, on) => Run.setValue(name, on)
            }
            RunDetailsCard {
                id: detailsCard
                editable: true
                title: qsTr("About this run")
                help: qsTr("Saved with the run; editable later in Runs.")
                folderNote: qsTr("in this project, named with your parameters when the run starts")
                locked: root.formLocked
                cornerText: root.formLocked ? qsTr("Notes stay editable") : qsTr("Optional")
                padding: 0
                border.width: 0
                color: Theme.clear
                name: Run.name
                sample: Run.sample
                notes: Run.notes
                folderName: Run.folderName
                onNameEdited: text => Run.setName(text)
                onSampleEdited: text => Run.setSample(text)
                onNotesCommitted: text => Run.setNotes(text)
                onStartRequested: root.startRequested()
                onAddRequested: root.addRequested()
            }
            // what the run writes: the columns of its layout
            AppLabel {
                id: writesLine
                objectName: "writesLine"
                visible: Run.columns.length > 0
                text: ExperimentWords.writes(Run.columns)
                role: "detail"
                wrap: true
                Layout.fillWidth: true
                Layout.preferredWidth: 0
                Layout.minimumWidth: 0
            }
        }
        // What it will do: every level the run sets, in order, drawn (an experiment without a plan has none).
        Rectangle {
            id: previewBox
            objectName: "previewBox"
            visible: Run.plan.levels !== undefined
            implicitHeight: previewColumn.implicitHeight + Theme.space3 * 2
            radius: Theme.radiusMedium
            color: Theme.surfaceSide
            border.width: Theme.borderWidth
            border.color: Theme.divider
            Layout.fillWidth: !root.wide
            Layout.preferredWidth: root.wide ? Theme.cardMinWidth : -1
            Layout.minimumWidth: 0
            Layout.alignment: Qt.AlignTop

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
                    text: ExperimentWords.planCount(Run.plan)
                    role: "muted"
                    wrap: true
                    Layout.fillWidth: true
                    Layout.preferredWidth: 0
                }
                Repeater {
                    id: previewLines
                    model: Object.keys(Run.plan.levels ?? ({}))

                    AppLabel {
                        required property string modelData
                        objectName: "previewLine"
                        text: qsTr("%1 %2").arg(root.roles.find(item => item.name === modelData)?.label ?? modelData)
                            .arg(ExperimentWords.planPath(Run.plan.levels?.[modelData], root.unitOf(modelData)))
                        role: "small"
                        color: ExperimentWords.planPaths(Run.plan).find(item => item.role === modelData)?.swept ? Theme.accentText : Theme.success
                        font.features: Theme.tabularDigits
                        wrap: true
                        Layout.fillWidth: true
                        Layout.preferredWidth: 0
                    }
                }
                RunPlanDrawing {
                    id: previewDrawing
                    objectName: "previewDrawing"
                    paths: ExperimentWords.planPaths(Run.plan).map(item => ({ levels: item.levels, color: item.swept ? Theme.accent : Theme.success, dashed: !item.swept }))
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
    }
}
