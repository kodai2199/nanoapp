pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Layouts
import NanoApp.Theme
import NanoApp.Controls
import NanoApp.Bridge
import NanoApp.Screens

// The Live section of the experiment's page, 3: the plot, with the result, its actions and the readings of the
// channels the run uses, and the log after it. Reads `Run`; what only the page can do goes out as a signal.
ColumnLayout {
    id: root
    required property ExperimentState info
    required property var experiment
    required property bool showGoing
    required property string exportNote
    readonly property string resultText: root.info.failed ? qsTr("Stopped by an error") : RunWords.outcomeText(root.info.outcome)
    // points, time (a finished run only), safe or not, then what was exported (or why not)
    readonly property string resultDetail: {
        const result = Run.view
        if (!root.info.ended)
            return ""
        const parts = []
        // a channel left on is not "at zero": the line says where it was left instead
        const outputs = result.safe === true && result.kept.length > 0 ? RunWords.keptList(result.kept, !root.info.failed)
            : RunWords.outputsText(result.safe)
        // a channel meant to stay on that the ending zeroed: the line says so
        const zeroed = result.safe === true && result.keepZeroed.length > 0 ? RunWords.keepZeroed(result.keepZeroed) : ""
        if (root.info.failed) {
            parts.push(outputs)
            if (zeroed !== "")
                parts.push(zeroed)
            parts.push(RunWords.pointsSaved(result.points))
        } else {
            parts.push(RunWords.pointsText(result.points))
            if (root.info.outcome === "done")
                parts.push(Format.duration(result.elapsed))
            parts.push(outputs)
            if (zeroed !== "")
                parts.push(zeroed)
            const saved = RunWords.savedAs(result.exported)
            if (result.exporting === true)
                parts.push(qsTr("Exporting…"))
            else if (saved !== "")
                parts.push(saved)
        }
        for (const problem of result.exportProblems)
            parts.push(problem)
        return parts.join(" · ")
    }
    // What each channel of the run going, else of the form, reads now, one line each:
    // "gate -1.000 V · 1.24 pA".
    readonly property var readingRows: {
        const found = []
        for (const role of root.experiment.roles ?? []) {
            for (const pick of (root.info.going ? Run.runForm.picks : Run.picks)[role.name] ?? []) {
                const items = Instruments.readings[pick.channel] ?? []
                if (items.length > 0)
                    found.push({ role: role.label, items: items })
            }
        }
        return found
    }
    // Where the outputs of a paused run stay: each channel it uses, with its first reading that has a number.
    readonly property var pausedRoles: root.readingRows.map(row => {
        const reading = row.items.find(item => !isNaN(parseFloat(item.value)))
        return reading ? { role: row.role, value: reading.value, unit: reading.unit } : null
    }).filter(item => item !== null)
    readonly property alias plotCard: plotCard
    readonly property alias readingsLine: readingsLine
    // which way the swept role goes and which leg of its path this is ("gate going up · leg 1 of 2")
    readonly property string legText: ExperimentWords.legText(root.info.going ? Run.runPlan : Run.plan, Run.view.points, root.experiment)
    readonly property alias liveCard: liveCard
    property int number: 3
    // The window's height, and what the page's scrolling area shows of it. The plot's card aims at `Theme.plotShare` of the
    // first, less when the Live card would not fit the second: its title and padding, a line of readings and a margin under it.
    property real windowHeight
    property real viewHeight
    readonly property real plotCardHeight: Theme.plotCardHeight(root.windowHeight, root.viewHeight,
        liveCard.padY * 2 + liveCard.head.implicitHeight + Theme.space3 + liveCard.bodySpacing + Theme.space5 + Theme.space3)
    readonly property alias exportButton: exportButton
    readonly property alias showButton: showButton
    readonly property alias logCard: logCard
    signal exportRequested
    signal copyRequested(string text)

    spacing: Theme.gridGap

    // 3 Live: the plot with its readings under it, in a card of its own
    ExperimentSection {
        id: liveCard
        number: root.number
        title: qsTr("Live")
        tone: root.showGoing || root.info.ended ? "accent" : "muted"
        // the readings sit right under the plot
        bodySpacing: Theme.space2
        Layout.fillHeight: true
        Layout.minimumHeight: Theme.cardMinWidth
        RunPlotCard {
            id: plotCard
            // the log's lines come after the plot, and the sidebar's foot comes only after the log
            tabTarget: logCard.visible ? logCard.view.lineView : null
            plotHeight: Theme.cardHeight + Theme.space7
            belowPlot: 0
        Layout.fillHeight: true
        Layout.preferredHeight: plotCard.idle && !root.showGoing ? -1 : root.plotCardHeight
        Layout.maximumHeight: plotCard.idle && !root.showGoing ? Number.POSITIVE_INFINITY : root.plotCardHeight
        padding: 0
        border.width: 0
        color: Theme.clear
            onCurrentPlotChanged: if (root.info.mine && Run.plot !== plotCard.currentPlot) Run.setPlot(plotCard.currentPlot)
            idle: root.info.runPlots.length === 0 && !root.info.ended
            going: root.showGoing
            progressLeft: RunWords.progressText(Run.view)
            progressMiddle: qsTr("%1 elapsed").arg(Format.duration(Run.view.elapsed))
            progressRight: RunWords.progress(Run.view) >= 0 && Run.view.remaining !== null && Run.view.state !== "stopping" && Run.view.state !== "making safe" ? qsTr("about %1 left").arg(Format.duration(Run.view.remaining)) : ""
            progressValue: RunWords.progress(Run.view)
            idleText: qsTr("Not started")
            emptyText: root.info.ended ? qsTr("No points saved") : qsTr("The plot appears when the run starts")
            resultTone: root.info.notSafe ? "notsafe" : RunWords.resultTone(root.info.outcome) // lint-ok: code, not shown
            resultText: root.resultText
            resultDetail: root.resultDetail
            details: root.info.failed ? [Run.view.error, Run.view.errorDetail].filter(part => part !== "").join("\n") : ""
            detailFacts: root.info.failed ? Run.view.errorFacts : []
            noteText: root.exportNote
            noteAction: qsTr("Show")
            onNoteActivated: Run.showFolder()
            onCopyDetails: Run.copyDetails()
            plots: root.info.runPlots.length > 0 ? root.info.runPlots
                : (root.experiment.plots ?? []).map(item => ({ title: item.kind === "map" ? RunWords.mapTitle(item.titleLabels?.ys[0] ?? item.z, item.titleLabels?.x ?? item.x, item.titleLabels?.y ?? item.y) : item.title ?? RunWords.plotTitle(item.titleLabels?.ys ?? item.y, item.titleLabels?.x ?? item.x), feed: null, logY: false }))
            AppButton {
                id: exportButton
                objectName: "exportButton"
                visible: root.info.kept
                text: qsTr("Export as…")
                iconName: "external-link"
                small: true
                keys: [KeyLabels.ctrlE]
                onClicked: root.exportRequested()
            }
            AppButton {
                id: showButton
                objectName: "showButton"
                visible: root.info.kept
                text: qsTr("Show in the file manager")
                iconName: "folder"
                small: true
                onClicked: Run.showFolder()
            }
        }
        // what each channel reads now, under the plot (one group per role, set apart), and which leg of the sweep this is
        Flow {
            id: readingsLine
            objectName: "liveReadings"
            visible: root.showGoing && root.readingRows.length > 0
            spacing: Theme.space5
            Layout.fillWidth: true
            Layout.minimumWidth: 0
            Repeater {
                model: root.readingRows
                AppLabel {
                    required property var modelData
                    objectName: "liveReading"
                    // StyledText: each number in bold, the words around it as they are
                    text: qsTr("%1 %2").arg(modelData.role).arg(modelData.items.map(item => (item.label !== "" ? item.label + " " : "") + "<b>" + item.value + "</b> " + item.unit).join(" · ")) // lint-ok: markup around numbers, not words
                    textFormat: Text.StyledText
                    role: "detail"
                    font.features: Theme.tabularDigits
                }
            }
            AppLabel {
                objectName: "liveLeg"
                visible: root.legText !== ""
                text: root.legText
                role: "detail"
                color: Theme.textMuted
            }
        }
    }
    RunLogCard {
        id: logCard
        source: Run.log
        visible: root.info.runState !== "idle"
        onCopied: text => root.copyRequested(text)
    }
}
