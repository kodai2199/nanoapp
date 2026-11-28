pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Layouts
import NanoApp.Theme

// Numbered steps: `{title, text, state}` with state "done", "current" or "todo". The current one is ringed.
ColumnLayout {
    id: root

    property var steps: []

    spacing: Theme.space3
    Accessible.role: Accessible.List
    Accessible.name: steps.length > 0 ? steps[0].title : ""

    Repeater {
        model: root.steps

        RowLayout {
            id: step

            required property int index
            required property var modelData
            readonly property string stepState: modelData.state ?? ""

            spacing: Theme.space3
            Layout.fillWidth: true
            Accessible.role: Accessible.ListItem
            Accessible.name: modelData.title
            Accessible.description: modelData.text ?? ""

            Rectangle {
                implicitWidth: Theme.space5
                implicitHeight: Theme.space5
                radius: Theme.radiusFull
                color: step.stepState === "done" ? Theme.accent
                    : step.stepState === "current" ? Theme.accentSoft : Theme.surfaceSunken
                border.width: step.stepState !== "done" && step.stepState !== "current" ? Theme.borderWidth : Theme.focusWidth
                border.color: step.stepState !== "done" && step.stepState !== "current" ? Theme.divider : Theme.accent
                Layout.alignment: Qt.AlignTop

                Icon {
                    visible: step.stepState === "done"
                    anchors.centerIn: parent
                    name: "check"
                    size: Theme.iconSmall
                    color: Theme.accentContrast
                }
                AppLabel {
                    visible: step.stepState !== "done"
                    anchors.centerIn: parent
                    text: String(step.index + 1)
                    role: "detail"
                    font.weight: Theme.weightBold
                    color: step.stepState === "current" ? Theme.accentText : Theme.textMuted
                }
            }
            ColumnLayout {
                spacing: 0
                Layout.fillWidth: true
                Layout.minimumWidth: 0

                AppLabel {
                    text: step.modelData.title
                    role: "name"
                    color: step.stepState !== "done" && step.stepState !== "current" ? Theme.textSecondary : Theme.text
                    Layout.fillWidth: true
                }
                AppLabel {
                    visible: (step.modelData.text ?? "") !== ""
                    text: step.modelData.text ?? ""
                    color: Theme.textMuted
                    wrap: true
                    Layout.fillWidth: true
                }
            }
        }
    }
}
