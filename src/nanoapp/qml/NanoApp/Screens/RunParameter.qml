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
    // an editable switch drawn as "Off | <label>" (the experiment page's form)
    property bool asChoice: false
    // the width beside other fields (compact): as wide as the label needs, so it stays one line
    property real fieldWidth: Theme.compactFieldWidth
    // the label is the heading's heading: no line of its own (the control keeps it as its name)
    property bool nameless: false
    // a choice drawn as a row of segments: beside others it takes its natural width, at the left
    readonly property bool segmentedRow: item.asChoice && item.param.kind === "choice" && item.param.choices.length <= item.segments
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
    readonly property var made: fieldLoader.item
    readonly property Item input: made ? (made.field ?? made) : null
    readonly property Item fileField: item.param.kind === "file" ? made : null
    readonly property string current: String(item.held ?? "")
    // a read-only card's unit: the one beside the value it shows (none after a dash or a text of
    // each sample's values, which carries its own)
    readonly property string unitText: item.param.shown !== undefined ? (item.param.shownUnit ?? "")
        : item.param.value === null || item.param.value === undefined ? "" : item.param.unit
    // the most options a choice draws as a segmented row; more are a list
    readonly property int segments: 4

    signal valueEdited(string name, string text)
    signal switchEdited(string name, bool on)
    signal fileChosen(string name, string url)
    signal fileAgain(string name)

    spacing: Theme.space1
    Layout.columnSpan: item.span
    Layout.fillWidth: !item.compact && !item.segmentedRow
    Layout.preferredWidth: item.segmentedRow ? item.fieldWidth : !item.compact ? -1 : item.fieldWidth
    Layout.minimumWidth: item.segmentedRow ? item.fieldWidth : item.asChoice ? Theme.compactFieldWidth : 0
    Layout.alignment: Qt.AlignTop

    AppLabel {
        id: labelLine
        objectName: "parameterLabel"
        // A switch carries its label itself: this line stays (blank) so the switch is level
        // with the fields beside it.
        readonly property bool blank: item.param.kind === "switch" && item.editable
        visible: !item.nameless
        text: blank ? " " : item.param.label
        Accessible.ignored: blank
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
                    : item.param.shown ?? (item.param.value === null || item.param.value === undefined ? "\u2013" : String(item.param.value))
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
    Loader {
        id: fieldLoader
        active: item.editable
        visible: active
        sourceComponent: item.param.kind === "choice" ? (item.param.choices.length <= item.segments ? segmentedField : choiceField)
            : item.param.kind === "switch" ? (item.asChoice ? switchChoice : switchField)
            : item.param.kind === "text" ? textField
            : item.param.kind === "file" ? fileField : numberField
        Layout.fillWidth: true
        Layout.minimumWidth: 0
    }
    AppLabel {
        id: errorLine
        objectName: "errorLine"
        visible: item.editable && item.problem !== "" && item.param.kind !== "number"
            && item.param.kind !== "integer" && item.param.kind !== "text"
        text: item.problem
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
    Component {
        id: numberField

        AppNumberField {
            enabled: !item.locked
            text: item.current
            unit: item.param.unit
            errorText: item.problem
            accessibleName: item.param.label
            field.objectName: "parameterInput"
            field.onTextEdited: item.valueEdited(item.param.name, field.text)
        }
    }
    Component {
        id: textField

        AppTextField {
            enabled: !item.locked
            text: item.current
            errorText: item.problem
            field.objectName: "parameterInput"
            field.onTextEdited: item.valueEdited(item.param.name, field.text)
        }
    }
    Component {
        id: choiceField

        AppComboBox {
            enabled: !item.locked
            model: item.param.choices.map((choice, at) => ({ value: String(choice), text: item.param.choiceLabels?.[at] ?? String(choice) }))
            currentValue: item.current
            field.objectName: "parameterInput"
            Accessible.name: item.param.label
            onActivated: value => item.valueEdited(item.param.name, String(value))
        }
    }
    // Choices are text: they match the held value as text.
    Component {
        id: segmentedField

        AppSegmented {
            enabled: !item.locked
            objectName: "parameterInput"
            label: item.param.label
            model: item.param.choices.map((choice, at) => ({ value: String(choice), text: item.param.choiceLabels?.[at] ?? String(choice) }))
            currentValue: item.current
            onActivated: value => item.valueEdited(item.param.name, String(value))
        }
    }
    Component {
        id: switchChoice

        AppSegmented {
            enabled: !item.locked
            objectName: "parameterInput"
            label: item.param.label
            model: [{ value: false, text: qsTr("Off") }, { value: true, text: item.param.label }]
            currentValue: item.held === true
            onActivated: value => item.switchEdited(item.param.name, value === true)
        }
    }
    Component {
        id: switchField

        AppSwitch {
            enabled: !item.locked
            label: item.param.label
            checked: item.held === true
            objectName: "parameterInput"
            onToggled: {
                item.switchEdited(item.param.name, checked)
                checked = Qt.binding(() => item.held === true)
            }
        }
    }
    Component {
        id: fileField

        RunFileField {
            objectName: "fileField"
            enabled: !item.locked
            entry: item.entry
            suffixes: item.param.suffixes ?? []
            label: item.param.label
            field.objectName: "parameterInput"
            onChosen: url => item.fileChosen(item.param.name, url)
            onReadAgain: item.fileAgain(item.param.name)
        }
    }
}
