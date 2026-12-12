pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Layouts
import NanoApp.Theme
import NanoApp.Controls

// One setting of a pick, in its row: label and a control by kind (number or text field, switch, a choice of up
// to four options as a segmented row and more as a list), and why it is wrong under it. What the control holds
// comes from `held` (the form's text, or true or false for a switch), never from its own typing, so the caret
// stays while the form answers.
ColumnLayout {
    id: item

    // `{name, label, kind, unit, choices, ...}` of the declaration
    required property var spec
    property var held
    // why it is wrong, one sentence ("" when right)
    property string problem
    property bool locked: false
    readonly property string current: String(item.held ?? "")
    // the most options a choice draws as a segmented row
    readonly property int segments: 4
    readonly property alias label: settingLabel
    readonly property alias problemLine: problemLine
    // the control that takes the value: its text field or box when it has one, else itself
    readonly property var made: fieldLoader.item
    readonly property Item input: made ? (made.field ?? made) : null

    signal valueEdited(string name, string text)
    signal switchEdited(string name, bool on)

    objectName: "pickSetting"
    spacing: Theme.space1
    Layout.alignment: Qt.AlignTop

    AppLabel {
        id: settingLabel
        objectName: "pickSettingLabel"
        // a switch carries its label itself; the line stays so a switch levels with the fields beside it
        readonly property bool blank: item.spec.kind === "switch"
        text: blank ? "\u00a0" : item.spec.label
        Accessible.ignored: blank
        role: "muted"
        Layout.fillWidth: true
        Layout.minimumWidth: 0
    }
    Loader {
        id: fieldLoader
        sourceComponent: item.spec.kind === "choice" ? (item.spec.choices.length <= item.segments ? segmentedField : choiceField)
            : item.spec.kind === "switch" ? switchField
            : item.spec.kind === "text" ? textField : numberField
        Layout.fillWidth: true
        Layout.minimumWidth: 0
    }
    AppLabel {
        id: problemLine
        objectName: "pickSettingProblem"
        visible: item.problem !== "" && item.spec.kind !== "number" && item.spec.kind !== "integer" && item.spec.kind !== "text"
        text: item.problem
        role: "small"
        color: Theme.danger
        wrap: true
        Layout.fillWidth: true
        Layout.preferredWidth: 0
        Layout.minimumWidth: 0
    }

    Component {
        id: numberField
        AppNumberField {
            enabled: !item.locked
            text: item.current
            unit: item.spec.unit
            errorText: item.problem
            Accessible.name: item.spec.label
            field.objectName: "pickInput"
            field.onTextEdited: item.valueEdited(item.spec.name, field.text)
        }
    }
    Component {
        id: textField
        AppTextField {
            enabled: !item.locked
            text: item.current
            errorText: item.problem
            Accessible.name: item.spec.label
            field.objectName: "pickInput"
            field.onTextEdited: item.valueEdited(item.spec.name, field.text)
        }
    }
    Component {
        id: segmentedField
        AppSegmented {
            objectName: "pickInput"
            enabled: !item.locked
            label: item.spec.label
            model: item.spec.choices.map((choice, at) => ({ value: String(choice), text: item.spec.choiceLabels?.[at] ?? String(choice) }))
            currentValue: item.current
            onActivated: value => item.valueEdited(item.spec.name, String(value))
        }
    }
    Component {
        id: choiceField
        AppComboBox {
            enabled: !item.locked
            model: item.spec.choices.map((choice, at) => ({ value: String(choice), text: item.spec.choiceLabels?.[at] ?? String(choice) }))
            currentValue: item.current
            field.objectName: "pickInput"
            accessibleName: item.spec.label
            onActivated: value => item.valueEdited(item.spec.name, String(value))
        }
    }
    Component {
        id: switchField
        AppSwitch {
            objectName: "pickInput"
            enabled: !item.locked
            label: item.spec.label
            checked: item.held === true
            onToggled: {
                item.switchEdited(item.spec.name, checked)
                checked = Qt.binding(() => item.held === true)
            }
        }
    }
}
