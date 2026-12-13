import QtQuick
import QtQuick.Layouts
import NanoApp.Theme
import NanoApp.Controls

// The column names of the Runs table. Each has the share of the width that the rows give their
// column (`Theme.runColumns`) and never less than its own word, so a name stands over its column
// whatever the runs are. The rows take the same least widths (`minimums`).
RowLayout {
    id: root

    required property bool all
    required property bool roomy
    // The least width of each column, by the key of `Theme.runColumns`: its header word.
    readonly property var minimums: ({
        when: whenHead.wanted, experiment: experimentHead.wanted, project: projectHead.wanted, name: nameHead.wanted,
        sample: sampleHead.wanted, parameters: parametersHead.wanted, points: pointsHead.wanted, duration: durationHead.wanted
    })

    spacing: Theme.space2

    component Head: AppLabel {
        id: head
        required property string column
        // The word as it is drawn, whatever width the layout gives it.
        readonly property real wanted: Math.ceil(metrics.advanceWidth)
        objectName: "columnHead"
        role: "caps"
        elide: Text.ElideRight
        Layout.fillWidth: true
        Layout.preferredWidth: 0
        Layout.minimumWidth: wanted
        Layout.horizontalStretchFactor: Theme.runColumns[column]
        TextMetrics {
            id: metrics
            font: head.font
            text: head.text
        }
    }

    Head {
        id: whenHead
        column: "when"
        text: qsTr("When")
    }
    Head {
        id: experimentHead
        column: "experiment"
        text: qsTr("Experiment")
    }
    Head {
        id: projectHead
        column: "project"
        visible: root.all
        text: qsTr("Project")
    }
    Head {
        id: nameHead
        column: "name"
        text: qsTr("Name")
    }
    Head {
        id: sampleHead
        column: "sample"
        text: qsTr("Sample")
    }
    Head {
        id: parametersHead
        column: "parameters"
        visible: root.roomy
        text: qsTr("Parameters")
    }
    Head {
        id: pointsHead
        column: "points"
        text: qsTr("Points")
        horizontalAlignment: Text.AlignRight
    }
    Head {
        id: durationHead
        column: "duration"
        text: qsTr("Time")
        horizontalAlignment: Text.AlignRight
    }
    AppLabel {
        objectName: "columnHead"
        role: "caps"
        text: qsTr("Outcome")
        Layout.preferredWidth: Theme.runOutcomeWidth
    }
}
