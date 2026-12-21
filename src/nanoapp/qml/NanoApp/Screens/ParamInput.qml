pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Layouts
import NanoApp.Bridge
import NanoApp.Theme
import NanoApp.Controls

// The input of one parameter, or one setting of a pick, by its kind: number (with the slider and arrows it
// declares), text, choice (buttons up to four options, a list from five), switch, multi-select (a box each) or
// file. What it holds comes from `held` (text; true or false; the ticked options), never its own typing, so the
// caret stays while the form answers; `edited` gives what the person chose in that same shape.
Loader {
    id: root
    // `{name, label, kind, unit, min, max, slider, step, choices, choiceLabels, suffixes}`
    required property var param
    property var held
    // why it is wrong (a sentence; none when right)
    property string problem
    property bool locked: false
    // a file parameter's `Run.files[name]`
    property var entry: ({})
    property string inputName: "parameterInput" // lint-ok: object name, not shown
    readonly property string current: String(root.held ?? "")
    // what takes the keys: a field's text box, the first box of a multi-select, else the control itself
    readonly property var control: root.item
    readonly property Item input: root.control ? (root.control.field ?? root.control) : null
    readonly property var options: root.param.choices?.map((choice, at) => ({ value: String(choice), text: root.param.choiceLabels?.[at] ?? String(choice) }))
    signal edited(var value)
    signal fileChosen(string url)
    signal fileAgain
    function ticked(choice: string): bool {
        return Array.from(root.held ?? []).some(one => String(one) === choice)
    }
    sourceComponent: root.param.kind === "choice" ? (root.param.segmented ? segmentedField : choiceField)
        : root.param.kind === "multi" ? multiField
        : root.param.kind === "switch" ? switchField
        : root.param.kind === "text" ? textField
        : root.param.kind === "file" ? fileField : numberField
    // the field, and beside it (under it on a narrow form) the slider that moves its number
    Component {
        id: numberField
        GridLayout {
            readonly property alias numberField: number
            readonly property alias slider: slider
            readonly property alias errorLine: number.errorLine
            readonly property Item field: number.field
            readonly property bool sliding: (root.param.slider ?? "") !== ""
            columns: sliding && width >= Theme.compactFieldWidth + Theme.space3 + Theme.sliderWidth ? 2 : 1
            columnSpacing: Theme.space3
            rowSpacing: Theme.space2
            AppNumberField {
                id: number
                enabled: !root.locked
                compact: parent.sliding
                text: root.current
                unit: root.param.unit
                errorText: root.problem
                accessibleName: Format.plain(root.param.label)
                step: root.param.step ?? 0
                lower: root.param.min ?? -Infinity
                upper: root.param.max ?? Infinity
                field.objectName: root.inputName
                field.onTextEdited: root.edited(field.text)
                onStepped: text => root.edited(text)
                Layout.alignment: Qt.AlignTop
            }
            AppSlider {
                id: slider
                visible: parent.sliding
                enabled: !root.locked
                label: Format.plain(root.param.label)
                lo: root.param.min ?? 0
                hi: root.param.max ?? 1
                log: root.param.slider === "log"
                step: root.param.step > 0 ? root.param.step : root.param.kind === "integer" ? 1 : 0
                number: isFinite(parseFloat(root.current.replace(",", "."))) ? parseFloat(root.current.replace(",", ".")) : lo
                onNumberMoved: moved => root.edited(String(moved))
                Layout.fillWidth: true
                Layout.alignment: Qt.AlignTop
            }
        }
    }
    Component {
        id: textField
        AppTextField {
            enabled: !root.locked
            text: root.current
            errorText: root.problem
            field.objectName: root.inputName
            field.onTextEdited: root.edited(field.text)
        }
    }
    Component {
        id: segmentedField
        AppSegmented {
            // as tall as a field, so a choice keeps its place whether a field shares its line or not
            implicitHeight: Theme.controlHeight
            enabled: !root.locked
            objectName: root.inputName
            label: Format.plain(root.param.label)
            model: root.options
            currentValue: root.current
            onActivated: value => root.edited(String(value))
        }
    }
    Component {
        id: choiceField
        AppComboBox {
            enabled: !root.locked
            model: root.options
            currentValue: root.current
            field.objectName: root.inputName
            accessibleName: Format.plain(root.param.label)
            onActivated: value => root.edited(String(value))
        }
    }
    Component {
        id: switchField
        AppSwitch {
            enabled: !root.locked
            label: root.param.label
            quantities: true
            checked: root.held === true
            objectName: root.inputName
            onToggled: {
                root.edited(checked)
                checked = Qt.binding(() => root.held === true)
            }
        }
    }
    Component {
        id: multiField
        Flow {
            readonly property alias boxes: boxes
            readonly property Item field: boxes.itemAt(0)
            spacing: Theme.space3
            Repeater {
                id: boxes
                model: root.options
                AppCheckBox {
                    id: box
                    required property var modelData
                    enabled: !root.locked
                    objectName: root.inputName
                    label: box.modelData.text
                    checked: root.ticked(box.modelData.value)
                    onToggled: {
                        root.edited(root.options.filter(one => one.value === box.modelData.value ? checked : root.ticked(one.value)).map(one => one.value))
                        checked = Qt.binding(() => root.ticked(box.modelData.value))
                    }
                }
            }
        }
    }
    Component {
        id: fileField
        RunFileField {
            objectName: "fileField"
            enabled: !root.locked
            entry: root.entry
            hint: root.param.fromFile ?? false
            reading: Run.reading === root.param.name
            suffixes: root.param.suffixes ?? []
            label: Format.plain(root.param.label)
            field.objectName: root.inputName
            onChosen: url => root.fileChosen(url)
            onReadAgain: root.fileAgain()
        }
    }
}
