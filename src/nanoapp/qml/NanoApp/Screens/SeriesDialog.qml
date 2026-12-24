import QtQuick
import QtQuick.Layouts
import NanoApp.Theme
import NanoApp.Controls
import NanoApp.Bridge

// "Add a series…": one run of the open experiment for each value of one numeric parameter, typed as a list
// ("0.1, 0.2, 0.5") or a range ("0.1:0.5:0.1"). `Queue.seriesPreview` reads it as it is typed and says how
// many runs it makes or what is wrong; Add is on only for a good one. The page adds (it keeps the form's notes).
// Over the instruments' temperature each step sets the controller and waits: the dialog then asks what for
// (`settle`: the tolerance, the dwell and the time limit, as typed).
AppFormDialog {
    id: root
    objectName: "seriesDialog"

    // The declared parameters of the open experiment (name, label, kind).
    property var parameters: []
    readonly property var numeric: root.parameters.filter(item => item.kind === "number" || item.kind === "integer")
    // The waiting runs a series repeats (ids), empty for the open experiment's own form: the targets are then
    // the ones every one of them has (`Queue.sharedTargets`), and the dialog says how many runs that makes.
    property var ids: []
    readonly property bool repeating: root.ids.length > 0
    readonly property var choices: root.repeating ? Queue.sharedTargets(root.ids).map(item => ({ value: item.target, text: item.label, unit: item.unit })) : root.numeric.map(item => ({ value: item.name, text: item.label, unit: item.unit, kind: item.kind }))
    property string parameter: ""
    readonly property var chosen: root.choices.find(item => item.value === root.parameter)
    readonly property string unit: root.chosen?.unit ?? ""
    // what the values typed are read as: a save that moves it, or drops the target, empties them
    readonly property string meaning: root.chosen === undefined ? "" : root.chosen.kind + " " + root.unit
    onMeaningChanged: valuesField.text = ""
    readonly property alias parameterBox: parameterBox
    readonly property alias valuesField: valuesField
    readonly property alias waitSwitch: waitSwitch
    readonly property alias previewLine: previewLine
    readonly property alias holdingLine: holdingLine
    readonly property alias noteLine: noteLine
    readonly property alias toleranceField: toleranceField
    readonly property alias dwellField: dwellField
    readonly property alias timeoutField: timeoutField
    readonly property var settle: ({ tolerance: toleranceField.text, dwell: dwellField.text, timeout: timeoutField.text })
    readonly property var preview: root.repeating ? Queue.repeatPreview(root.ids, root.parameter, valuesField.text, root.settle) : Queue.seriesPreview(root.parameter, valuesField.text, root.settle)
    readonly property bool good: root.parameter !== "" && root.preview.problem !== undefined
        && root.preview.problem.code === undefined && root.preview.count > 0
    // ask the queue to hold between the runs of the series (off each time the sheet opens)
    property bool waitBetween: false
    // Add was chosen on a good series.
    signal added(string parameter, string text, bool waitBetween, var settle)
    // Add was chosen on a good series over the waiting runs `ids`.
    signal repeated(var ids, string parameter, string text, bool waitBetween, var settle)

    ready: root.good
    onSubmitted: {
        if (root.repeating)
            root.repeated(root.ids, root.parameter, valuesField.text, root.waitBetween, root.settle)
        else
            root.added(root.parameter, valuesField.text, root.waitBetween, root.settle)
        root.close()
    }

    title: root.repeating ? qsTr("Repeat as a series") : qsTr("Add a series")
    cancelText: qsTr("Cancel")
    cancelName: "seriesCancel"
    submitText: qsTr("Add")
    submitName: "seriesAdd"
    initialFocus: valuesField.field
    onAboutToShow: {
        valuesField.text = ""
        toleranceField.text = "0.1"
        dwellField.text = "60"
        timeoutField.text = "1800"
        root.waitBetween = false
        root.parameter = root.choices.length > 0 ? root.choices[0].value : ""
    }

    AppComboBox {
        id: parameterBox
        label: qsTr("Parameter")
        model: root.choices
        currentValue: root.parameter
        onActivated: value => root.parameter = value
        Layout.fillWidth: true
    }
    AppTextField {
        id: valuesField
        field.objectName: "seriesValuesInput"
        label: qsTr("Values") + (root.unit ? " (" + root.unit + ")" : "")
        placeholderText: qsTr("0.1, 0.2, 0.5 or 0.1:0.5:0.1")
        Layout.fillWidth: true
    }
    // what each step of a series over the temperature waits for
    RowLayout {
        visible: root.preview.settles === true
        spacing: Theme.space2
        Layout.fillWidth: true
        AppTextField {
            id: toleranceField
            field.objectName: "seriesToleranceInput"
            label: qsTr("Tolerance (K)")
            Layout.fillWidth: true
        }
        AppTextField {
            id: dwellField
            field.objectName: "seriesDwellInput"
            label: qsTr("Dwell (s)")
            Layout.fillWidth: true
        }
        AppTextField {
            id: timeoutField
            field.objectName: "seriesTimeoutInput"
            label: qsTr("Time limit (s)")
            Layout.fillWidth: true
        }
    }
    AppSwitch {
        id: waitSwitch
        objectName: "seriesWaitBetween"
        label: root.ids.length > 1 ? qsTr("Wait for me between steps") : qsTr("Wait for me between runs")
        checked: root.waitBetween
        onToggled: root.waitBetween = checked
        Layout.fillWidth: true
    }
    AppLabel {
        id: previewLine
        text: ExperimentWords.seriesText(root.preview)
        color: root.good ? Theme.textSecondary : valuesField.text === "" ? Theme.textMuted : Theme.danger
        wrap: true
        Layout.fillWidth: true
        Layout.minimumWidth: 0
    }
    // a said problem of the series that does not stop it (`preview.note`)
    AppLabel {
        id: noteLine
        visible: Messages.has(root.preview.note)
        text: Messages.said(root.preview.note)
        color: Theme.warning
        wrap: true
        Layout.fillWidth: true
        Layout.minimumWidth: 0
    }
    AppLabel {
        id: holdingLine
        visible: root.waitBetween && root.good && root.preview.count > 1
        text: qsTr("%n runs, holding between them", "", root.preview.count)
        color: Theme.warning
        wrap: true
        Layout.fillWidth: true
        Layout.minimumWidth: 0
    }
}
