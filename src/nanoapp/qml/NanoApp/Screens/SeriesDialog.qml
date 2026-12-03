import QtQuick
import QtQuick.Layouts
import NanoApp.Theme
import NanoApp.Controls
import NanoApp.Bridge

// "Add a series…": one run of the open experiment for each value of one numeric parameter, typed as a list
// ("0.1, 0.2, 0.5") or a range ("0.1:0.5:0.1"). `Queue.seriesPreview` reads it as it is typed and says how
// many runs it makes or what is wrong; Add is on only for a good one. The page adds (it keeps the form's notes).
AppDialog {
    id: root
    objectName: "seriesDialog"

    // The declared parameters of the open experiment (name, label, kind).
    property var parameters: []
    readonly property var numeric: root.parameters.filter(item => item.kind === "number" || item.kind === "integer")
    readonly property var choices: root.numeric.map(item => ({ value: item.name, text: item.label }))
    property string parameter: ""
    readonly property var preview: Queue.seriesPreview(root.parameter, valuesField.text)
    readonly property bool good: root.parameter !== "" && root.preview.problem !== undefined
        && root.preview.problem.code === undefined && root.preview.count > 0
    // ask the queue to hold between the runs of the series (off each time the sheet opens)
    property bool waitBetween: false
    signal submitted(string parameter, string text, bool waitBetween)

    function submit() {
        if (!root.good)
            return
        root.submitted(root.parameter, valuesField.text, root.waitBetween)
        root.close()
    }

    title: qsTr("Add a series")
    initialFocus: valuesField.field
    onAboutToShow: {
        valuesField.text = ""
        root.waitBetween = false
        root.parameter = root.choices.length > 0 ? root.choices[0].value : ""
        parameterBox.currentValue = root.parameter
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
        onAccepted: root.submit()
    }
    AppSwitch {
        objectName: "seriesWaitBetween"
        label: qsTr("Wait for me between runs")
        checked: root.waitBetween
        onToggled: root.waitBetween = checked
        Layout.fillWidth: true
    }
    AppLabel {
        objectName: "seriesPreview"
        text: ExperimentWords.seriesText(root.preview, root.parameters)
        color: root.good ? Theme.textSecondary : valuesField.text === "" ? Theme.textMuted : Theme.danger
        wrap: true
        Layout.fillWidth: true
        Layout.minimumWidth: 0
    }
    AppLabel {
        objectName: "seriesHolding"
        visible: root.waitBetween && root.good && root.preview.count > 1
        text: qsTr("%n runs, holding between them", "", root.preview.count)
        color: Theme.warning
        wrap: true
        Layout.fillWidth: true
        Layout.minimumWidth: 0
    }

    buttons: [
        AppButton {
            objectName: "seriesCancel"
            text: qsTr("Cancel")
            onClicked: root.close()
        },
        AppButton {
            objectName: "seriesAdd"
            text: qsTr("Add")
            variant: "accent"
            enabled: root.good
            onClicked: root.submit()
        }
    ]
}
