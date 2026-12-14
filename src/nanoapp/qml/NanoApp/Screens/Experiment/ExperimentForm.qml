pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Layouts
import NanoApp.Theme
import NanoApp.Controls
import NanoApp.Bridge
import NanoApp.Screens

// The form of the experiment's page: the roles, the parameters, what the run writes, the ways to more than
// one run, Details and the queue. Reads `Run` and `Queue`; edits go to `Run`, and what only the page can
// do (Start, adding to the queue, the series dialog) goes out as a signal.
ColumnLayout {
    id: root
    required property var experiment
    required property var parameters
    required property string ref
    required property bool formLocked
    required property bool elsewhere
    required property bool queueable
    // the series dialog has a numeric parameter to run over
    required property bool seriesEnabled
    // what is wrong with each field, in words
    readonly property var problemTexts: {
        const found = {}
        for (const name of Object.keys(Run.problems))
            found[name] = Messages.said(Run.problems[name])
        return found
    }
    readonly property alias rolesCard: rolesCard
    readonly property alias paramsCard: paramsCard
    readonly property alias detailsCard: detailsCard
    readonly property alias addToQueueButton: addToQueueButton
    readonly property alias addSeriesButton: addSeriesButton
    readonly property alias writesLine: writesLine
    readonly property alias moreRunsTitle: moreRunsTitle
    readonly property alias addToQueueNote: addToQueueNote
    readonly property alias addSeriesNote: addSeriesNote
    readonly property alias queueCard: queueCard
    readonly property alias queueActions: queueActionsColumn
    signal startRequested
    signal addToQueueRequested
    signal seriesRequested
    // "Repeat as a series…" on the waiting runs `ids`.
    signal repeatRequested(var ids)

    spacing: Theme.gridGap

    RunRolesCard {
        id: rolesCard
        roles: root.experiment.roles ?? []
        picks: Run.picks
        hidden: Run.hidden
        problems: Run.problems
        benchRoles: Bench.roles
        locked: root.formLocked
        onAddRequested: (role, channel) => Run.addPick(role, channel)
        onRemoveRequested: (role, index) => Run.removePick(role, index)
        onMoveRequested: (role, from, to) => Run.movePick(role, from, to)
        onChannelChosen: (role, index, channel) => Run.setPickChannel(role, index, channel)
        onSettingEdited: (role, index, name, value) => Run.setPickSetting(role, index, name, value)
        onAtEndChosen: (role, index, atEnd) => Run.setPickAtEnd(role, index, atEnd)
    }
    RunParametersCard {
        id: paramsCard
        editable: true
        locked: root.formLocked
        cornerText: qsTr("Locked while measuring")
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
    // More than one run: queue the form as it is, or make one run for each value of a parameter.
    ColumnLayout {
        id: queueActionsColumn
        objectName: "queueActions"
        spacing: Theme.space2
        Layout.fillWidth: true
        Layout.minimumWidth: 0

        AppLabel {
            id: moreRunsTitle
            objectName: "moreRunsTitle"
            text: qsTr("More than one run?")
            role: "muted"
        }
        // Side by side while both fit whole, one under the other when not.
        Flow {
            id: moreRuns
            spacing: Theme.space3
            Layout.fillWidth: true
            Layout.preferredWidth: 0

            // while another experiment runs, the one above is the way on: not two of them
            ColumnLayout {
                visible: !root.elsewhere
                spacing: Theme.space1
                width: Math.min(moreRuns.width, Math.max(addToQueueButton.implicitWidth, Math.floor((moreRuns.width - moreRuns.spacing) / 2)))

                AppButton {
                    id: addToQueueButton
                    objectName: "addToQueueButton"
                    text: qsTr("Add to queue")
                    enabled: root.queueable
                    keys: [KeyLabels.ctrlShiftEnter]
                    onClicked: root.addToQueueRequested()
                }
                AppLabel {
                    id: addToQueueNote
                    objectName: "addToQueueNote"
                    text: Queue.on ? qsTr("Adds to the running queue") : qsTr("Run several, one after the other")
                    role: "detail"
                    wrap: true
                    Layout.fillWidth: true
                }
            }
            ColumnLayout {
                spacing: Theme.space1
                width: Math.min(moreRuns.width, Math.max(addSeriesButton.implicitWidth, Math.floor((moreRuns.width - moreRuns.spacing) / 2)))

                AppButton {
                    id: addSeriesButton
                    objectName: "addSeriesButton"
                    text: qsTr("Add a series…")
                    enabled: root.seriesEnabled
                    onClicked: root.seriesRequested()
                }
                AppLabel {
                    id: addSeriesNote
                    objectName: "addSeriesNote"
                    text: qsTr("One run for each value of a parameter")
                    role: "detail"
                    wrap: true
                    Layout.fillWidth: true
                }
            }
        }
    }
    RunDetailsCard {
        id: detailsCard
        editable: true
        title: qsTr("Details (optional)")
        folderNote: qsTr("in this project, named with your parameters when the run starts")
        locked: root.formLocked
        cornerText: root.formLocked ? qsTr("Notes stay editable") : ""
        name: Run.name
        sample: Run.sample
        notes: Run.notes
        folderName: Run.folderName
        onNameEdited: text => Run.setName(text)
        onSampleEdited: text => Run.setSample(text)
        onNotesCommitted: text => Run.setNotes(text)
        onStartRequested: root.startRequested()
        onAddRequested: root.addToQueueRequested()
    }
    QueueCard {
        id: queueCard
        parameters: root.parameters
        onSeriesRequested: ids => root.repeatRequested(ids)
        onEmptied: addToQueueButton.forceActiveFocus(Qt.TabFocusReason)
    }
}
