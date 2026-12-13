import QtQuick
import QtQuick.Layouts
import NanoApp.Theme
import NanoApp.Controls

// The column names of the Runs table. Each has the share of the width that the rows give their
// column (`Theme.runColumns`) and never less than its own word, so a name stands over its column
// whatever the runs are. When, Points and Time are fixed (`widths`): the wider of their word and a
// constant sample of what a row puts there, never measured from the rows; only a window too narrow for
// them all takes some of it back, down to the word. The rows take the same widths and least widths.
RowLayout {
    id: root

    required property bool all
    required property bool roomy
    // The width of each fixed column, by its key: a sample or its word, the wider.
    readonly property var widths: ({ when: whenHead.fixedWidth, points: pointsHead.fixedWidth, duration: durationHead.fixedWidth })
    // The least width of each column: its header word.
    readonly property var minimums: ({
        when: whenHead.wanted, experiment: experimentHead.wanted, project: projectHead.wanted, name: nameHead.wanted,
        sample: sampleHead.wanted, parameters: parametersHead.wanted, points: pointsHead.wanted, duration: durationHead.wanted
    })

    spacing: Theme.space2

    component Head: AppLabel {
        id: head
        property real share: -1
        // What a row puts under this name, when the column is fixed (empty: it takes a share).
        property string sample
        // The word as it is drawn, whatever width the layout gives it.
        readonly property real wanted: Math.ceil(metrics.advanceWidth)
        // The width of a fixed column: its word or its sample, the wider.
        readonly property real fixedWidth: Math.max(wanted, Math.ceil(sampleMetrics.advanceWidth))
        objectName: "columnHead"
        role: "caps"
        elide: Text.ElideRight
        Layout.fillWidth: true
        Layout.preferredWidth: sample === "" ? 0 : fixedWidth
        Layout.maximumWidth: sample === "" ? Number.POSITIVE_INFINITY : fixedWidth
        Layout.minimumWidth: wanted
        Layout.horizontalStretchFactor: share
        TextMetrics {
            id: metrics
            font: head.font
            text: head.text
        }
        // In the font of the cells of a row.
        TextMetrics {
            id: sampleMetrics
            font.family: Theme.fontFamily
            font.pixelSize: Theme.textBody
            font.features: Theme.tabularDigits
            text: head.sample
        }
    }

    Head {
        id: whenHead
        sample: root.roomy ? "2026-05-21 12:35" : "28 May 12:35" // lint-ok: only measured, never shown
        text: qsTr("When")
    }
    Head {
        id: experimentHead
        share: Theme.runColumns.experiment
        text: qsTr("Experiment")
    }
    Head {
        id: projectHead
        share: Theme.runColumns.project
        visible: root.all
        text: qsTr("Project")
    }
    Head {
        id: nameHead
        share: Theme.runColumns.name
        text: qsTr("Name")
    }
    Head {
        id: sampleHead
        share: Theme.runColumns.sample
        text: qsTr("Sample")
    }
    Head {
        id: parametersHead
        share: Theme.runColumns.parameters
        visible: root.roomy
        text: qsTr("Parameters")
    }
    Head {
        id: pointsHead
        sample: "00000"
        text: qsTr("Points")
        horizontalAlignment: Text.AlignRight
    }
    Head {
        id: durationHead
        sample: "0:00:00"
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
