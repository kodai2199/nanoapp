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

    signal startRequested
    signal addRequested

    spacing: Theme.space3
    Layout.fillWidth: true
    Layout.preferredWidth: 0
    Layout.minimumWidth: 0

    RunParametersCard {
        id: paramsCard
        editable: true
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
        onDefaultsClicked: Run.defaults()
    }
    RunDetailsCard {
        id: detailsCard
        editable: true
        title: qsTr("About this run")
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
    // What the run writes: the columns of its layout.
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
    // What it will do: every level the run sets, in order (an experiment without a plan has none).
    ColumnLayout {
        id: previewBox
        objectName: "previewBox"
        visible: Run.plan.levels !== undefined
        spacing: Theme.space1
        Layout.fillWidth: true

        AppLabel {
            text: qsTr("What it will do")
            role: "name"
        }
        AppLabel {
            id: previewCount
            objectName: "previewCount"
            text: ExperimentWords.planCount(Run.plan)
            role: "muted"
        }
        Repeater {
            id: previewLines
            model: Object.keys(Run.plan.levels ?? ({}))

            AppLabel {
                required property string modelData
                objectName: "previewLine"
                text: qsTr("%1 %2").arg(root.roles.find(item => item.name === modelData)?.label ?? modelData)
                    .arg(ExperimentWords.planPath(Run.plan.levels?.[modelData]))
                font.features: Theme.tabularDigits
                wrap: true
                Layout.fillWidth: true
                Layout.preferredWidth: 0
            }
        }
    }
}
