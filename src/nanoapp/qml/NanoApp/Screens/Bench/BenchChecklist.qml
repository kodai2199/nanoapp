pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Layouts
import NanoApp.Theme
import NanoApp.Controls
import NanoApp.Bridge
import NanoApp.Screens

// The steps still to do on a bench with instruments, one button each; the screen takes the focus where a step is done.
RowLayout {
    id: root
    objectName: "benchChecklist"

    // A run has the instruments: the steps are off then.
    required property bool inRun
    readonly property Item steps: stepList

    signal stepPicked(string name)

    // On an empty bench the numbered first-use steps below say the same three steps.
    visible: Bench.instruments.length > 0 && Bench.steps.some(item => !item.done)
    spacing: Theme.space2

    Repeater {
        id: stepList
        model: Bench.steps

        AppButton {
            required property int index
            required property var modelData

            readonly property string step: modelData.name
            text: qsTr("%1 %2").arg(index + 1).arg(BenchWords.stepTitle(modelData.name))
            readonly property string tick: modelData.done ? "check" : "" // lint-ok: an icon name, not shown
            iconName: tick
            enabled: !root.inRun
            onClicked: root.stepPicked(modelData.name)
        }
    }
}
