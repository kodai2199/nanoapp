pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Layouts
import NanoApp.Theme
import NanoApp.Controls
import NanoApp.Bridge
import NanoApp.Screens

// The columns of the runs table: the header row and the probes that measure them. A probe row and the widest
// outcome, experiment and project say how wide each column is, so the header and every row agree; a column
// is never narrower than its header word. The table reads the widths from here.
Item {
    id: root

    required property bool all
    required property real listWidth
    readonly property alias heads: heads
    readonly property bool parametersFit: probe.parametersFit
    readonly property real outcomeNeed: probe.outcomeNeed
    readonly property real outcomeSingle: probe.outcomeSingle
    readonly property real experimentNeed: probe.experimentNeed
    readonly property int whenWidth: probe.whenWidth
    // the date the short way, when the row is too short for it whole (the full date is the tooltip)
    readonly property bool whenCompact: !probe.whenFit
    readonly property real whenMargin: probe.whenMargin
    readonly property bool experimentOn: probe.experimentFit
    readonly property int whenFullWidth: Math.max(Math.ceil(whenFullProbe.implicitWidth), whenHead.wanted)
    readonly property int whenShortWidth: Math.max(Math.ceil(whenShortProbe.implicitWidth), whenHead.wanted)
    readonly property var whenKinds: distinct(Runs.whole, row => String(row.when ?? "").slice(0, 7) + (String(row.when ?? "").slice(8, 10) < "10"))
    readonly property real columnGap: probe.columnGap
    // Room kept at the right end of every row, for its menu button.
    readonly property int rightInset: probe.rightPadding
    readonly property int nameMinWidth: Math.max(probe.nameBase, nameHead.wanted)
    readonly property real nameNeed: nameProbe.implicitWidth
    readonly property real nameColumn: probe.nameColumn
    readonly property bool pointsFit: probe.pointsFit
    readonly property int sampleColumn: Math.max(probe.sampleBase, sampleHead.wanted)
    // points never cut: the column holds the longest (tabular digits, so the length says the width).
    readonly property int pointsColumn: Math.max(probe.pointsBase, pointsHead.wanted, Math.ceil(pointsProbe.implicitWidth))
    // Where each name, and each project, first differs from the most alike other of the whole list.
    readonly property var nameKeeps: keepsOf(Runs.whole.map(row => row.name))
    readonly property var projectKeeps: keepsOf(Runs.whole.map(row => row.project))
    // A duration is never cut: the column holds the longest (the digits are tabular, so the length says the width).
    readonly property int durationColumn: Math.max(probe.durationBase, durationHead.wanted, Math.ceil(durationProbe.implicitWidth))
    readonly property int experimentMinWidth: Math.ceil(experimentHead.wanted)
    readonly property int projectMinWidth: Math.max(Math.ceil(projectWord.implicitWidth), Math.min(Math.ceil(projectProbe.implicitWidth), Theme.space7 * 2))
    readonly property int projectWant: Math.min(Math.max(Math.ceil(projectProbe.implicitWidth), root.projectMinWidth), Theme.space7 * 4)
    readonly property real projectColumn: root.all ? probe.projectColumn : 0
    readonly property var projectKinds: distinct(Runs.whole, row => row.project)
    readonly property real outcomeColumn: probe.outcomeColumn
    readonly property real experimentColumn: probe.experimentColumn
    readonly property real experimentFloor: probe.experimentFloor
    readonly property var outcomeKinds: distinct(Runs.whole, row => row.outcome + "|" + row.tags.join(","))
    readonly property var experimentKinds: distinct(Runs.whole, row => row.kind + "|" + row.experiment)
    readonly property int parametersMinWidth: Math.ceil(parametersHead.wanted)

    // The few longest names: they stand for all of them in measuring the name column.
    function longest(rows, count) {
        return rows.slice().sort((a, b) => b.name.length - a.name.length).slice(0, count)
    }

    // For each text, how far it agrees with its nearest neighbour in order (the most alike other text).
    function keepsOf(texts) {
        const sorted = Array.from(new Set(texts)).sort()
        const keeps = {}
        const agree = (a, b) => {
            let n = 0
            while (n < a.length && n < b.length && a[n] === b[n])
                n++
            return n
        }
        for (let i = 0; i < sorted.length; i++) {
            keeps[sorted[i]] = Math.max(i > 0 ? agree(sorted[i - 1], sorted[i]) : 0,
                                        i + 1 < sorted.length ? agree(sorted[i], sorted[i + 1]) : 0)
        }
        return keeps
    }

    function distinct(rows, key) {
        const seen = {}
        const found = []
        for (const row of rows) {
            const id = key(row)
            if (!seen[id]) {
                seen[id] = true
                found.push(row)
            }
        }
        return found
    }

    RowLayout {
        id: heads
        anchors.fill: parent
    spacing: probe.columnGap
        Layout.fillWidth: true
        Layout.minimumWidth: 0
        Layout.leftMargin: Theme.space4
        Layout.rightMargin: Theme.space4
        Layout.preferredHeight: Theme.controlHeight

        component Column: AppLabel {
            id: head
            // the word as it is drawn, whatever width the layout gives it
            readonly property real wanted: Math.ceil(metrics.advanceWidth)
            TextMetrics {
                id: metrics
                font: head.font
                text: head.text
            }
            objectName: "columnHead"
            role: "caps"
            elide: Text.ElideRight
        }

        Column {
            id: whenHead
            text: qsTr("When")
            Layout.preferredWidth: probe.whenWidth
            Layout.maximumWidth: probe.whenWidth
            Layout.rightMargin: probe.whenMargin
        }
        Column {
            id: experimentHead
            visible: probe.experimentOn
            text: qsTr("Experiment")
            Layout.preferredWidth: root.experimentColumn
            Layout.maximumWidth: root.experimentColumn
        }
        Loader {
            id: projectHead
            active: root.all
            visible: root.all
            Layout.preferredWidth: root.projectColumn
            Layout.maximumWidth: root.projectColumn
            sourceComponent: Column {
                text: qsTr("Project")
                width: projectHead.width
            }
        }
        Column {
            id: nameHead
            text: qsTr("Name")
            Layout.preferredWidth: root.nameColumn
            Layout.maximumWidth: root.nameColumn
        }
        Column {
            id: sampleHead
            text: qsTr("Sample")
            Layout.preferredWidth: root.sampleColumn
            Layout.maximumWidth: root.sampleColumn
        }
        Column {
            id: parametersHead
            visible: probe.parametersFit
            text: qsTr("Parameters")
            Layout.fillWidth: true
            Layout.preferredWidth: 0
            Layout.minimumWidth: root.parametersMinWidth
        }
        Item {
            visible: !probe.parametersFit
            Layout.fillWidth: true
            Layout.preferredWidth: 0
        }
        Column {
            id: pointsHead
            visible: probe.pointsOn
            text: qsTr("Points")
            horizontalAlignment: Text.AlignRight
            Layout.preferredWidth: root.pointsColumn
            Layout.maximumWidth: root.pointsColumn
        }
        Column {
            id: durationHead
            text: qsTr("Time")
            horizontalAlignment: Text.AlignRight
            Layout.preferredWidth: root.durationColumn
            Layout.maximumWidth: root.durationColumn
        }
        Column {
            id: outcomeHead
            text: qsTr("Outcome")
            Layout.preferredWidth: root.outcomeColumn
            Layout.maximumWidth: root.outcomeColumn
        }
    }

    Item {
        width: 0
        height: 0
        clip: true

        ColumnLayout {
            id: outcomeProbe

            Repeater {
                model: root.outcomeKinds

                AppRunRow.Outcome {
                    required property var modelData

                    probe: true
                    Layout.preferredWidth: need
                    outcome: modelData.outcome === "running" ? "" : modelData.outcome
                    outcomeText: RunWords.outcomeText(modelData.outcome === "running" ? "" : modelData.outcome)
                    tags: RunWords.tags(modelData, Run.state)
                }
            }
        }
        ColumnLayout {
            id: singleProbe

            Repeater {
                model: root.outcomeKinds

                AppRunRow.Outcome {
                    required property var modelData

                    probe: true
                    Layout.preferredWidth: widest
                    outcome: modelData.outcome === "running" ? "" : modelData.outcome
                    outcomeText: RunWords.outcomeText(modelData.outcome === "running" ? "" : modelData.outcome)
                    tags: RunWords.tags(modelData, Run.state)
                }
            }
        }
        ColumnLayout {
            id: whenFullProbe

            Repeater {
                model: root.whenKinds

                AppLabel {
                    required property var modelData

                    text: Format.when(modelData.when, Language.snapshot.language)
                    font.features: Theme.tabularDigits
                }
            }
        }
        ColumnLayout {
            id: whenShortProbe

            Repeater {
                model: root.whenKinds

                AppLabel {
                    required property var modelData

                    text: Format.shortWhen(modelData.when, Language.snapshot.language)
                    font.features: Theme.tabularDigits
                }
            }
        }
        ColumnLayout {
            id: nameProbe

            Repeater {
                model: root.longest(Runs.whole, 8)

                AppLabel {
                    required property var modelData

                    text: modelData.name
                    font.weight: Theme.weightBold
                }
            }
        }
        ColumnLayout {
            id: pointsProbe

            Repeater {
                model: root.distinct(Runs.whole, row => String(row.points).length)

                AppLabel {
                    required property var modelData

                    text: String(modelData.points)
                    font.features: Theme.tabularDigits
                }
            }
        }
        ColumnLayout {
            id: durationProbe

            Repeater {
                model: root.distinct(Runs.whole, row => row.duration.length)

                AppLabel {
                    required property var modelData

                    text: modelData.duration
                    font.features: Theme.tabularDigits
                }
            }
        }
        AppLabel {
            id: projectWord

            role: "caps"
            text: qsTr("Project")
        }
        ColumnLayout {
            id: projectProbe

            Repeater {
                model: root.projectKinds

                AppLabel {
                    required property var modelData

                    text: modelData.project
                }
            }
        }
        ColumnLayout {
            id: experimentProbe

            Repeater {
                model: root.experimentKinds

                AppLabel {
                    required property var modelData

                    text: modelData.experiment
                    leftPadding: modelData.kind === "analysis" ? Theme.iconTiny + Theme.space1 : 0
                }
            }
        }
    }
    // Measures the columns of a row for the header (a row's own fixed widths).
    AppRunRow {
        id: probe
        visible: false
        hasMenu: true
        width: root.listWidth
        height: 0
        showProject: root.all
        projectWidth: root.projectWant
        projectMinWidth: root.projectMinWidth
        parametersOn: probe.parametersFit
        nameNeed: root.nameNeed
        nameMinWidth: root.nameMinWidth
        pointsOn: probe.pointsFit
        sampleWidth: root.sampleColumn
        pointsWidth: root.pointsColumn
        durationWidth: root.durationColumn
        experimentMinWidth: root.experimentMinWidth
        parametersMinWidth: root.parametersMinWidth
        outcomeNeed: Math.max(outcomeProbe.implicitWidth, outcomeHead.wanted)
        outcomeSingle: Math.max(singleProbe.implicitWidth, outcomeHead.wanted)
        whenFullWidth: root.whenFullWidth
        whenShortWidth: root.whenShortWidth
        whenCompact: !probe.whenFit
        experimentOn: probe.experimentFit
        experimentNeed: experimentProbe.implicitWidth
    }
}
