pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Layouts
import NanoApp.Theme
import NanoApp.Controls
import NanoApp.Bridge
import NanoApp.Screens

// The right column of the experiment's page: the plot, with the result and its actions, the instruments
// the run uses and the log. Reads `Run`; what only the page can do goes out as a signal.
ColumnLayout {
    id: root
    required property ExperimentState info
    required property var experiment
    required property bool showGoing
    required property string exportNote
    required property var roleRows
    readonly property string resultText: root.info.failed ? qsTr("Stopped by an error") : RunWords.outcomeText(root.info.outcome)
    // points, time (a finished run only), safe or not, then what was exported (or why not)
    readonly property string resultDetail: {
        const result = root.info.result
        if (result.state === undefined)
            return ""
        const parts = []
        // a channel left on is not "at zero": the line says where it was left instead
        const outputs = result.safe === true && (result.kept ?? []).length > 0 ? RunWords.keptList(result.kept, !root.info.failed)
            : RunWords.outputsText(result.safe ?? null)
        // a channel meant to stay on that the ending zeroed: the line says so
        const zeroed = result.safe === true && (result.keepZeroed ?? []).length > 0 ? RunWords.keepZeroed(result.keepZeroed) : ""
        if (root.info.failed) {
            parts.push(outputs)
            if (zeroed !== "")
                parts.push(zeroed)
            parts.push(RunWords.pointsSaved(result.points ?? 0))
        } else {
            parts.push(RunWords.pointsText(result.points ?? 0))
            if (root.info.outcome === "done")
                parts.push(Format.duration(result.duration ?? 0))
            parts.push(outputs)
            if (zeroed !== "")
                parts.push(zeroed)
            const saved = RunWords.savedAs(result.exported ?? [])
            if (result.exporting === true)
                parts.push(qsTr("Exporting…"))
            else if (saved !== "")
                parts.push(saved)
        }
        for (const problem of result.exportProblems ?? [])
            parts.push(problem)
        return parts.join(" · ")
    }
    readonly property alias plotCard: plotCard
    readonly property alias exportButton: exportButton
    readonly property alias showButton: showButton
    readonly property alias openInRunsButton: openInRunsButton
    readonly property alias instrumentsCard: instrumentsCard
    readonly property alias logCard: logCard
    signal exportRequested
    signal openInRunsRequested
    signal benchRequested
    signal copyRequested(string text)

    spacing: Theme.gridGap

    RunPlotCard {
        id: plotCard
        Layout.fillHeight: true
        onCurrentPlotChanged: if (root.info.mine && Run.plot !== plotCard.currentPlot) Run.setPlot(plotCard.currentPlot)
        idle: root.info.runPlots.length === 0 && !root.info.ended
        going: root.showGoing
        progressLeft: Run.progress >= 0 ? qsTr("%1 of %2 points").arg(Run.doneCount).arg(Run.total) : RunWords.pointsText(Run.points)
        progressMiddle: qsTr("%1 elapsed").arg(Format.duration(Run.elapsed))
        progressRight: Run.progress >= 0 && Run.remaining >= 0 && Run.state !== "stopping" && Run.state !== "making safe" ? qsTr("about %1 left").arg(Format.duration(Run.remaining)) : ""
        progressValue: Run.progress
        idleText: qsTr("Not started")
        emptyText: root.info.ended ? qsTr("No points saved") : qsTr("The plot appears when the run starts")
        resultTone: root.info.notSafe ? "notsafe" : RunWords.resultTone(root.info.outcome) // lint-ok: code, not shown
        resultText: root.resultText
        resultDetail: root.resultDetail
        details: root.info.failed ? [root.info.result.error ?? "", root.info.result.errorDetail ?? ""].filter(part => part !== "").join("\n") : ""
        detailFacts: root.info.failed ? (root.info.result.errorFacts ?? []) : []
        noteText: root.exportNote
        noteAction: qsTr("Show")
        onNoteActivated: Run.showFolder()
        onCopyDetails: Run.copyDetails()
        plots: root.info.runPlots.length > 0 ? root.info.runPlots
            : (root.experiment.plots ?? []).map(item => ({ title: item.kind === "map" ? RunWords.mapTitle(item.titleLabels?.ys[0] ?? item.z, item.titleLabels?.x ?? item.x, item.y) : RunWords.plotTitle(item.titleLabels?.ys ?? item.y, item.titleLabels?.x ?? item.x), feed: null, logY: false }))
        AppButton {
            id: exportButton
            objectName: "exportButton"
            text: qsTr("Export as…")
            iconName: "external-link"
            small: true
            keys: [KeyLabels.ctrlE]
            onClicked: root.exportRequested()
        }
        AppButton {
            id: showButton
            objectName: "showButton"
            text: qsTr("Show in the file manager")
            iconName: "folder"
            small: true
            onClicked: Run.showFolder()
        }
        AppButton {
            id: openInRunsButton
            objectName: "openInRunsButton"
            text: qsTr("Open in Runs")
            iconName: "list"
            small: true
            onClicked: root.openInRunsRequested()
        }
    }
    RunInstrumentsCard {
        id: instrumentsCard
        roles: root.roleRows
        inRun: root.info.going || Bench.lent // a run has the bench: another page's channels are in it too
        onGoToBench: root.benchRequested()
    }
    RunLogCard {
        id: logCard
        source: Run.log
        visible: root.info.runState !== "idle"
        onCopied: text => root.copyRequested(text)
    }
}
