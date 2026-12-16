pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Layouts
import NanoApp.Theme
import NanoApp.Controls
// One parameter of the card: its label, the value as it ran (a read-only card) or the field by kind
// (an editable one: number, text, a choice of up to four as a segmented row and of more as a list, a
// switch, a file), the reason it is wrong and its help. What the field holds comes from `value` by the
// card, never from `param`, which stays as it is while the user types.
ColumnLayout {
    id: item

    // `{name, label, kind, unit, choices, help, ...}`; a read-only card's also `value`
    required property var param
    // what the form holds for it (text; true or false for a switch)
    property var held
    // why it is wrong (a sentence; none when right)
    property string problem
    // the value it had before an edit (a copy for the next run): "was 0.1"
    property string was
    // a file parameter's `Run.files[name]`
    property var entry: ({})
    property bool editable: false
    property bool locked: false
    // the experiment page's form: fields side by side, a choice at its own width
    property bool sideBySide: false
    // the width beside other fields (compact): as wide as the label needs, so it stays one line
    property real fieldWidth: Theme.compactFieldWidth
    // the label is the heading's text: no line of its own (the control keeps it as its name)
    property bool nameless: false
    // a choice drawn as a row of buttons: beside others it takes its natural width, left
    readonly property bool ownWidth: item.sideBySide && item.param.kind === "choice" && item.param.choices.length <= paramInput.segments
    // an editable switch carries its label itself: no line above it, and beside other fields it sits at the foot of the row, level with their inputs
    readonly property bool ownLabel: item.param.kind === "switch" && item.editable
    // a field its own short width, beside the others of its heading (numbers, choices, switches)
    property bool compact: false
    // how many columns of the card's grid it takes (a file field takes the row)
    property int span: 1
    readonly property alias label: labelLine
    readonly property alias valueLine: valueLabel
    readonly property alias unit: unitLine
    readonly property alias help: helpLine
    readonly property alias errorLine: errorLine
    readonly property alias wasLine: wasLine
    // the control that takes the value: its text field, box or button when it has one, else itself
    readonly property var made: paramInput.item
    readonly property Item input: paramInput.input
    readonly property Item fileField: item.param.kind === "file" ? made : null
    // a read-only card's unit: the one beside the value it shows (none after a dash or a text of
    // each sample's values, which carries its own)
    readonly property string unitText: item.param.shown !== undefined ? (item.param.shownUnit ?? "")
        : item.param.value === null || item.param.value === undefined ? "" : item.param.unit

    signal edited(string name, var value)
    signal fileChosen(string name, string url)
    signal fileAgain(string name)

    spacing: Theme.space1
    Layout.columnSpan: item.span
    Layout.fillWidth: !item.compact && !item.ownWidth
    Layout.preferredWidth: item.ownWidth ? item.fieldWidth : !item.compact ? -1 : item.fieldWidth
    Layout.minimumWidth: item.ownWidth ? item.fieldWidth : item.sideBySide ? Theme.compactFieldWidth : 0
    Layout.alignment: item.ownLabel ? Qt.AlignBottom : Qt.AlignTop

    AppLabel {
        id: labelLine
        objectName: "parameterLabel"
        visible: !item.nameless && !item.ownLabel
        text: item.param.label
        role: "muted"
        // a long label takes a second line, never cut; beside other fields it stays one line and elides
        // past the field's widest width (the full label shows as a tooltip)
        wrap: !item.compact
        Layout.fillWidth: true
        Layout.minimumWidth: 0

        HoverHandler {
            id: labelHover
        }
        AppToolTip {
            text: item.param.label
            visible: labelHover.hovered && labelLine.truncated && item.compact
        }
    }
    Rectangle {
        visible: !item.editable
        // a long text (each sample's value) wraps and the box grows with it
        implicitHeight: Math.max(Theme.controlHeight, valueLabel.implicitHeight + Theme.space2 * 2)
        radius: Theme.radiusMedium
        color: Theme.surfaceSide
        border.width: Theme.borderWidth
        border.color: Theme.divider
        Layout.fillWidth: true
        Layout.minimumWidth: 0

        RowLayout {
            anchors.fill: parent
            anchors.leftMargin: Theme.space3
            anchors.rightMargin: Theme.space3
            spacing: Theme.space2

            AppLabel {
                id: valueLabel
                objectName: "parameterValue"
                // no value: a dash alone, never "undefined" or a unit after it
                text: item.param.boolean === true ? RunWords.yesNo(item.param.value === true)
                    : item.param.shown ?? (item.param.value === null || item.param.value === undefined ? "\u2013" : Array.isArray(item.param.value) ? item.param.value.join(", ") : String(item.param.value))
                font.features: Theme.tabularDigits
                wrap: true
                Layout.fillWidth: true
                Layout.minimumWidth: 0
            }
            AppLabel {
                id: unitLine
                objectName: "parameterUnit"
                visible: item.unitText !== ""
                text: item.unitText
                role: "muted"
            }
        }
    }
    // made only when edited: a read-only page does not carry fields it never shows. One
    // control by kind.
    ParamInput {
        id: paramInput

        active: item.editable
        visible: active
        param: item.param
        held: item.held
        problem: item.problem
        locked: item.locked
        entry: item.entry
        onEdited: value => item.edited(item.param.name, value)
        onFileChosen: url => item.fileChosen(item.param.name, url)
        onFileAgain: item.fileAgain(item.param.name)
        Layout.fillWidth: true
        Layout.minimumWidth: 0
    }
    AppLabel {
        id: errorLine
        objectName: "errorLine"
        visible: item.editable && item.problem !== "" && item.param.kind !== "number"
            && item.param.kind !== "integer" && item.param.kind !== "text"
        text: item.param.kind === "multi" ? RunWords.ticks(item.param, item.held, item.problem) : item.problem
        role: "small"
        color: Theme.danger
        wrap: true
        Layout.fillWidth: true
        Layout.minimumWidth: 0
    }
    AppLabel {
        id: helpLine
        visible: item.editable && !item.compact && (item.param.help ?? "") !== ""
        text: item.param.help ?? ""
        role: "small"
        wrap: true
        Layout.fillWidth: true
        Layout.minimumWidth: 0
    }
    AppLabel {
        id: wasLine
        objectName: "wasLine"
        visible: item.was !== ""
        text: qsTr("was %1").arg(item.was)
        role: "small"
        color: Theme.warning
        Layout.fillWidth: true
    }
}
