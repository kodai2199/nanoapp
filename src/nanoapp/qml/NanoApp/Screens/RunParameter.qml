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
    // a small text the plugin put under this field (`Run.fieldNotes`): shown while it is not ""
    property string note
    // the value it had before an edit (a copy for the next run): "was 0.1"
    property string was
    // a file parameter's `Run.files[name]`
    property var entry: ({})
    property bool editable: false
    property bool locked: false
    // the label is the heading's text: no line of its own (the control keeps it as its name)
    property bool nameless: false
    property string inputName: "parameterInput" // lint-ok: object name, not shown
    // an editable switch carries its label itself: no line above it, and beside other fields it sits at the foot of the row, level with their inputs
    readonly property bool ownLabel: item.param.kind === "switch" && item.editable
    // in a pick's plan: a switch keeps its label line, blank, to level with the fields beside it, and a
    // problem wraps in the pick's width
    property bool inPick: false
    // a field in the lines of a form plan (a number, a switch): its help is said once under the lines
    property bool compact: false
    readonly property alias label: labelLine
    readonly property alias valueLine: valueLabel
    readonly property alias unit: unitLine
    readonly property alias help: helpLine
    readonly property alias noteLine: noteLine
    readonly property alias errorLine: errorLine
    readonly property alias wasLine: wasLine
    // the control that takes the value: its text field, box or button when it has one, else itself
    readonly property var made: paramInput.item
    readonly property Item input: paramInput.input
    // the foot of its input: what the fields of a line of a plan keep level
    readonly property real inputBottom: paramInput.y + paramInput.height
    readonly property Item fileField: item.param.kind === "file" ? made : null
    // a read-only card's unit: the one beside the value it shows (none after a dash or a text of
    // each sample's values, which carries its own)
    readonly property string unitText: item.param.shown !== undefined ? (item.param.shownUnit ?? "")
        : item.param.value === null || item.param.value === undefined ? "" : item.param.unit

    signal edited(string name, var value)
    signal fileChosen(string name, string url)
    signal fileAgain(string name)

    spacing: Theme.space1
    // in the card's grid a file or a multi-select takes the row
    Layout.columnSpan: ["file", "multi"].includes(item.param.kind) ? Math.max(1, (item.parent as GridLayout)?.columns ?? 1) : 1 // lint-ok: field kinds, not shown
    Layout.fillWidth: true
    Layout.minimumWidth: 0
    Layout.alignment: item.ownLabel ? Qt.AlignBottom : Qt.AlignTop

    AppLabel {
        id: labelLine
        objectName: "parameterLabel"
        visible: !item.nameless && (!item.ownLabel || item.inPick)
        quantity: item.ownLabel ? "\u00a0" : item.param.label
        Accessible.ignored: item.ownLabel
        role: "muted"
        // a long label takes a second line, never cut
        wrap: true
        Layout.fillWidth: true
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
        inputName: item.inputName
        onEdited: value => item.edited(item.param.name, value)
        onFileChosen: url => item.fileChosen(item.param.name, url)
        onFileAgain: item.fileAgain(item.param.name)
        Layout.fillWidth: true
        Layout.minimumWidth: 0
    }
    AppMessageLine {
        id: errorLine
        objectName: "errorLine"
        visible: item.editable && item.problem !== "" && item.param.kind !== "number"
            && item.param.kind !== "integer" && item.param.kind !== "text"
        text: item.param.kind === "multi" ? RunWords.ticks(item.param, item.held, item.problem) : item.problem
        role: "small"
        Layout.preferredWidth: item.inPick ? 0 : -1
    }
    AppLabel {
        id: helpLine
        visible: item.editable && !item.compact && (item.param.help ?? "") !== ""
        text: item.param.help ?? ""
        role: "small"
        wrap: true
        Layout.fillWidth: true
    }
    AppLabel {
        id: noteLine
        objectName: "noteLine"
        visible: item.editable && item.note !== ""
        text: item.note
        role: "small"
        wrap: true
        Layout.fillWidth: true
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
