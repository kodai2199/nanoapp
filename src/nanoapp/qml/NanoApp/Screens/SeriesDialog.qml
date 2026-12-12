import QtQuick
import QtQuick.Layouts
import NanoApp.Theme
import NanoApp.Controls
import NanoApp.Bridge

// "Add a series…": one run of the open experiment for each value of one numeric parameter, typed as a list
// ("0.1, 0.2, 0.5") or a range ("0.1:0.5:0.1"). `Queue.seriesPreview` reads it as it is typed and says how
// many runs it makes or what is wrong; Add is on only for a good one. The page adds (it keeps the form's notes).
AppFormDialog {
    id: root
    objectName: "seriesDialog"

    // The declared parameters of the open experiment (name, label, kind).
    property var parameters: []
    readonly property var numeric: root.parameters.filter(item => item.kind === "number" || item.kind === "integer")
    readonly property var choices: root.numeric.map(item => ({ value: item.name, text: item.label }))
    property string parameter: ""
    readonly property alias parameterBox: parameterBox
    readonly property alias valuesField: valuesField
    readonly property alias waitSwitch: waitSwitch
    readonly property alias previewLine: previewLine
    readonly property alias holdingLine: holdingLine
    readonly property var preview: Queue.seriesPreview(root.parameter, valuesField.text)
    readonly property bool good: root.parameter !== "" && root.preview.problem !== undefined
        && root.preview.problem.code === undefined && root.preview.count > 0
    // ask the queue to hold between the runs of the series (off each time the sheet opens)
    property bool waitBetween: false
    // Add was chosen on a good series.
    signal added(string parameter, string text, bool waitBetween)

    ready: root.good
    onSubmitted: {
        root.added(root.parameter, valuesField.text, root.waitBetween)
        root.close()
    }

    title: qsTr("Add a series")
    cancelText: qsTr("Cancel")
    cancelName: "seriesCancel"
    submitText: qsTr("Add")
    submitName: "seriesAdd"
    initialFocus: valuesField.field
    onAboutToShow: {
        valuesField.text = ""
        root.waitBetween = false
        root.parameter = root.choices.length > 0 ? root.choices[0].value : ""
    }

    AppComboBox {
        id: parameterBox
        objectName: "seriesParameter"
        field.objectName: "seriesParameterInput"
        label: qsTr("Parameter")
        model: root.choices
        currentValue: root.parameter
        onActivated: value => root.parameter = value
        Layout.fillWidth: true
    }
    AppTextField {
        id: valuesField
        objectName: "seriesValues"
        field.objectName: "seriesValuesInput"
        label: qsTr("Values")
        placeholderText: qsTr("0.1, 0.2, 0.5 or 0.1:0.5:0.1")
        Layout.fillWidth: true
    }
    AppSwitch {
        id: waitSwitch
        objectName: "seriesWaitBetween"
        label: qsTr("Wait for me between runs")
        checked: root.waitBetween
        onToggled: root.waitBetween = checked
        Layout.fillWidth: true
    }
    AppLabel {
        id: previewLine
        objectName: "seriesPreview"
        text: ExperimentWords.seriesText(root.preview, root.parameters)
        color: root.good ? Theme.textSecondary : valuesField.text === "" ? Theme.textMuted : Theme.danger
        wrap: true
        Layout.fillWidth: true
        Layout.minimumWidth: 0
    }
    AppLabel {
        id: holdingLine
        objectName: "seriesHolding"
        visible: root.waitBetween && root.good && root.preview.count > 1
        text: qsTr("%n runs, holding between them", "", root.preview.count)
        color: Theme.warning
        wrap: true
        Layout.fillWidth: true
        Layout.minimumWidth: 0
    }
}
