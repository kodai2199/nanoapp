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
    readonly property alias label: settingLabel
    readonly property alias problemLine: problemLine
    // the control that takes the value: its text field or box when it has one, else itself
    readonly property var made: paramInput.item
    readonly property Item input: paramInput.input
    // foot of its input: what the lines of a plan keep level
    readonly property real inputBottom: paramInput.y + paramInput.height

    signal edited(string name, var value)

    spacing: Theme.space1

    AppLabel {
        id: settingLabel
        // a switch carries its label itself; the line stays so a switch levels with the fields beside it
        readonly property bool blank: item.spec.kind === "switch"
        quantity: blank ? "\u00a0" : item.spec.label
        Accessible.ignored: blank
        role: "muted"
        // a label past its cells takes a second line, never cut (form_layout L1)
        wrap: true
        Layout.fillWidth: true
        Layout.minimumWidth: 0
    }
    ParamInput {
        id: paramInput

        param: item.spec
        held: item.held
        problem: item.problem
        locked: item.locked
        inputName: "pickInput" // lint-ok: object name, not shown
        onEdited: value => item.edited(item.spec.name, value)
        Layout.fillWidth: true
        Layout.minimumWidth: 0
    }
    AppLabel {
        id: problemLine
        visible: item.problem !== "" && item.spec.kind !== "number" && item.spec.kind !== "integer" && item.spec.kind !== "text"
        text: item.spec.kind === "multi" ? RunWords.ticks(item.spec, item.held, item.problem) : item.problem
        role: "small"
        color: Theme.danger
        wrap: true
        Layout.fillWidth: true
        Layout.preferredWidth: 0
        Layout.minimumWidth: 0
    }
}
