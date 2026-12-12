pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Layouts

// Where a run's data came from: the one card of the run view that knows it. A run shows its instruments, an
// analysis the runs it read (`kind` "analysis"); everything else in the view is the same for both.
ColumnLayout {
    id: root
    objectName: "runSourceCard"

    property string kind
    property var roles: []
    property var inputs: []
    readonly property alias instruments: instrumentsCard
    readonly property alias inputsCard: inputsCard
    signal inputOpened(string folder)

    readonly property bool analysis: root.kind === "analysis"

    spacing: 0
    Layout.fillWidth: true
    Layout.minimumWidth: 0
    Layout.alignment: Qt.AlignTop

    RunInstrumentsCard {
        id: instrumentsCard
        visible: !root.analysis
        roles: root.roles
    }
    RunInputsCard {
        id: inputsCard
        visible: root.analysis
        inputs: root.inputs
        onOpenRequested: folder => root.inputOpened(folder)
    }
}
