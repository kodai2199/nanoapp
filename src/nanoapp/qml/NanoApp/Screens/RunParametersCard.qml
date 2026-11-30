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
    // A field was changed (an editable card): the parameter's name and the text typed.
    signal valueEdited(string name, string text)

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
                Layout.fillWidth: true
                Layout.minimumWidth: 0
            }
            AppLabel {
                objectName: "parametersCorner"
                visible: root.cornerText !== ""
                text: root.cornerText
                role: "muted"
                elide: Text.ElideLeft
                Layout.maximumWidth: column.width / 2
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

                    objectName: "runParameter"
                    spacing: Theme.space1
                    Layout.fillWidth: true
                    Layout.minimumWidth: 0
                    Layout.alignment: Qt.AlignTop

                    AppLabel {
                        objectName: "parameterLabel"
                        text: item.modelData.label
                        role: "muted"
                        elide: Text.ElideRight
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
                    // made only when edited: a read-only page does not carry fields it never shows
                    Loader {
                        active: root.editable
                        visible: active
                        Layout.fillWidth: true
                        Layout.minimumWidth: 0
                        sourceComponent: AppNumberField {
                            enabled: !root.locked
                            text: String(item.modelData.value)
                            unit: item.modelData.unit
                            field.objectName: "parameterInput"
                            onAccepted: root.valueEdited(item.modelData.name, text)
                        }
                    }
                }
            }
        }
    }
}
