pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Layouts
import NanoApp.Theme
import NanoApp.Controls

// The parameters of a run, each as it ran (or, with `editable`, as a form lets them be changed: step 9).
// `parameters`: a list of `{name, label, value, unit, text}`. `locked` shows them read-only while a run goes.
Rectangle {
    id: root
    objectName: "runParametersCard"

    property string title: qsTr("Parameters")
    property string cornerText
    property var parameters: []
    property bool editable: false
    property bool locked: false
    // editable: what each field holds, by name (text; a switch holds true or false), and why a field is wrong
    // (a sentence by name; none when right).
    property var values: ({})
    property var problems: ({})
    // A field was changed (an editable card): the parameter's name and the text typed.
    signal valueEdited(string name, string text)
    // a switch was turned.
    signal switchEdited(string name, bool on)
    // "Defaults" in the corner of an editable card.
    signal defaultsClicked

    implicitHeight: column.implicitHeight + Theme.space4 * 2
    implicitWidth: Theme.cardMinWidth
    radius: Theme.radiusLarge
    color: Theme.surfaceCard
    border.width: Theme.borderWidth
    border.color: Theme.divider
    Layout.fillWidth: true
    Layout.minimumWidth: 0
    Layout.alignment: Qt.AlignTop
    Accessible.role: Accessible.Grouping
    Accessible.name: title

    ColumnLayout {
        id: column
        x: Theme.space4
        y: Theme.space4
        width: parent.width - Theme.space4 * 2
        spacing: Theme.space3

        RowLayout {
            spacing: Theme.space2
            Layout.fillWidth: true

            AppLabel {
                text: root.title
                role: "name"
                elide: Text.ElideRight
                Layout.fillWidth: !corner.visible
                Layout.minimumWidth: 0
            }
            AppButton {
                objectName: "defaultsButton"
                visible: root.editable && !root.locked
                text: qsTr("Defaults")
                variant: "quiet"
                small: true
                onClicked: root.defaultsClicked()
            }
            // takes the room the title leaves, text to the right edge
            AppLabel {
                id: corner
                objectName: "parametersCorner"
                visible: root.cornerText !== "" && (!root.editable || root.locked)
                text: root.cornerText
                role: "muted"
                elide: Text.ElideLeft
                horizontalAlignment: Text.AlignRight
                Layout.fillWidth: true
                Layout.minimumWidth: 0
            }
        }
        GridLayout {
            columns: column.width >= Theme.space7 * 5 ? 2 : 1
            columnSpacing: Theme.space3
            rowSpacing: Theme.space3
            uniformCellWidths: true
            Layout.fillWidth: true

            Repeater {
                model: root.parameters

                ColumnLayout {
                    id: item

                    required property var modelData
                    readonly property string current: String(root.values[modelData.name] ?? "")
                    readonly property string problem: root.problems[modelData.name] ?? ""

                    objectName: "runParameter"
                    spacing: Theme.space1
                    Layout.fillWidth: true
                    Layout.minimumWidth: 0
                    Layout.alignment: Qt.AlignTop

                    AppLabel {
                        objectName: "parameterLabel"
                        // A switch carries its label itself: this line stays (blank) so the switch is level
                        // with the fields beside it.
                        readonly property bool blank: item.modelData.kind === "switch" && root.editable
                        text: blank ? "\u00a0" : item.modelData.label
                        Accessible.ignored: blank
                        role: "muted"
                        wrap: true  // a long label takes a second line, never cut
                        Layout.fillWidth: true
                        Layout.minimumWidth: 0
                    }
                    Rectangle {
                        visible: !root.editable
                        implicitHeight: Theme.controlHeight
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
                                objectName: "parameterValue"
                                text: String(item.modelData.value)
                                font.features: Theme.tabularDigits
                                elide: Text.ElideRight
                                Layout.fillWidth: true
                                Layout.minimumWidth: 0
                            }
                            AppLabel {
                                objectName: "parameterUnit"
                                visible: item.modelData.unit !== ""
                                text: item.modelData.unit
                                role: "muted"
                            }
                        }
                    }
                    // made only when edited: a read-only page does not carry fields it never shows. One
            // control by kind; what it shows comes from `values` by name (never from the list of
            // declared parameters, which stays as it is while the user types).
                    Loader {
                        id: fieldLoader
                        active: root.editable
                        visible: active
                        sourceComponent: item.modelData.kind === "choice" ? choiceField
                            : item.modelData.kind === "switch" ? switchField
                            : item.modelData.kind === "text" ? textField : numberField
                        Layout.fillWidth: true
                        Layout.minimumWidth: 0
                    }
                    AppLabel {
                        objectName: "errorLine"
                        visible: root.editable && item.problem !== "" && item.modelData.kind !== "number"
                            && item.modelData.kind !== "integer" && item.modelData.kind !== "text"
                        text: item.problem
                        role: "small"
                        color: Theme.danger
                        wrap: true
                        Layout.fillWidth: true
                        Layout.minimumWidth: 0
                    }
                    AppLabel {
                        objectName: "parameterHelp"
                        visible: root.editable && (item.modelData.help ?? "") !== ""
                        text: item.modelData.help ?? ""
                        role: "small"
                        wrap: true
                        Layout.fillWidth: true
                        Layout.minimumWidth: 0
                    }
                    Component {
                        id: numberField

                        AppNumberField {
                            enabled: !root.locked
                            text: item.current
                            unit: item.modelData.unit
                            errorText: item.problem
                            field.objectName: "parameterInput"
                            field.onTextEdited: root.valueEdited(item.modelData.name, field.text)
                        }
                    }
                    Component {
                        id: textField

                        AppTextField {
                            enabled: !root.locked
                            text: item.current
                            errorText: item.problem
                            field.objectName: "parameterInput"
                            field.onTextEdited: root.valueEdited(item.modelData.name, field.text)
                        }
                    }
                    Component {
                        id: choiceField

                        AppComboBox {
                            enabled: !root.locked
                            model: item.modelData.choices.map(choice => ({ value: String(choice), text: String(choice) }))
                            currentValue: item.current
                            field.objectName: "parameterInput"
                            Accessible.name: item.modelData.label
                            onActivated: value => root.valueEdited(item.modelData.name, String(value))
                        }
                    }
                    Component {
                        id: switchField

                        AppSwitch {
                            enabled: !root.locked
                            label: item.modelData.label
                            checked: root.values[item.modelData.name] === true
                            objectName: "parameterInput"
                            onToggled: {
                                root.switchEdited(item.modelData.name, checked)
                                checked = Qt.binding(() => root.values[item.modelData.name] === true)
                            }
                        }
                    }
                }
            }
        }
    }
}
