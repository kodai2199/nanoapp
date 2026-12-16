pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Layouts
import NanoApp.Theme
import NanoApp.Controls
import NanoApp.Bridge
import NanoApp.Screens

// The Experiments card: the last experiment's state and the latest three (or the second step), and Use parameters / Choose experiment.
OverviewCard {
    id: root
    required property OverviewState info
    // The screen's Tab order: where Tab (by 1) and Shift+Tab (by -1) go from an item.
    required property var neighbour
    readonly property alias runAgainButton: runAgain
    readonly property alias chooseButton: chooseExperiment
    // What Enter does here, in words.
    readonly property string actionText: runAgain.visible ? runAgain.text : chooseExperiment.text

    // A section is wanted ("experiments").
    signal goTo(string section)
    // The last experiment is run again: its page opens with Start in focus.
    signal runAgainAsked(string ref)

    KeyNavigation.tab: root.neighbour(root, 1)
    KeyNavigation.backtab: root.neighbour(root, -1)
    objectName: "experimentsCard"
    title: root.info.hasRuns ? qsTr("Experiments") : OverviewWords.stepTitle(2)
    iconName: "flask-conical"
    number: root.info.hasRuns ? 0 : 2
    ringed: root.info.stepNow === 2
    dimmed: root.info.stepNow === 1
    keyName: "2"
    help: OverviewWords.fit("experiment") // lint-ok: code, not shown

    AppLabel {
        visible: !root.info.hasRuns
        text: OverviewWords.stepText(2)
        wrap: true
        Layout.fillWidth: true
    }
    AppStateDot {
        id: experimentState
        objectName: "experimentState"
        readonly property var line: root.info.offer !== undefined ? ExperimentWords.status(root.info.offer, Date.now() / 1000, ExperimentWords.finished(Run.view.busy, Run.view.outcome), Experiments.prepareProgress[root.info.offer.plugin]) : ({ tone: "idle", text: "" })
        visible: root.info.hasRuns && root.info.offer !== undefined
        // The last experiment, when it is the one going, is "Running" (the blocker's sentence is for the others).
        readonly property bool goingNow: root.info.going && root.info.runExperiment === (root.info.offer?.name ?? "")
        status: experimentState.goingNow ? "accent" : experimentState.line.tone
        text: qsTr("%1 · %2").arg(root.info.offer?.name ?? "").arg(experimentState.goingNow ? qsTr("Running") : experimentState.line.text)
        Layout.fillWidth: true
    }
    AppLabel {
        visible: root.info.hasRuns && Experiments.latest.length > 0
        text: qsTr("Latest experiments")
        role: "caps"
        color: Theme.textMuted
        Layout.topMargin: Theme.space1
    }
    Repeater {
        model: root.info.hasRuns ? Experiments.latest : []
        RowLayout {
            id: experimentRow
            required property var modelData
            objectName: "latestExperiment"
            spacing: Theme.space2
            Layout.fillWidth: true
            // The card gives the width: the row's texts never widen it (no layout loop).
            Layout.preferredWidth: 0
            AppLabel {
                objectName: "latestExperimentName"
                text: experimentRow.modelData.name
                role: "strong"
                elide: Text.ElideRight
                Layout.fillWidth: true
                Layout.minimumWidth: 0
            }
            AppLabel {
                text: Format.day(experimentRow.modelData.when, false, Language.language)
                role: "detail"
                color: Theme.textMuted
            }
        }
    }
    AppLabel {
        objectName: "experimentsCount"
        text: ExperimentWords.count(Experiments.offers)
        role: "detail"
        color: Theme.textMuted
        wrap: true  // a plugin that cannot be read is never cut off
        Layout.fillWidth: true
    }
    footer: [
        AppButton {
            id: runAgain
            KeyNavigation.tab: root.neighbour(runAgain, 1)
            KeyNavigation.backtab: root.neighbour(runAgain, -1)
            objectName: "runAgain"
            visible: root.info.hasRuns && root.info.canRun
            text: qsTr("Use these parameters")
            small: true
            variant: "accent"
            keys: root.info.step === "run" ? [KeyLabels.enter] : []
            onClicked: root.runAgainAsked(root.info.offer.ref)
        },
        AppButton {
            id: chooseExperiment
            KeyNavigation.tab: root.neighbour(chooseExperiment, 1)
            KeyNavigation.backtab: root.neighbour(chooseExperiment, -1)
            objectName: "chooseExperiment"
            text: qsTr("Choose experiment")
            small: true
            variant: !runAgain.visible && (root.info.step === "experiment" || !root.info.hasRuns) ? "accent" : "plain"
            keys: variant === "accent" && root.info.step === "experiment" ? [KeyLabels.enter] : []
            onClicked: root.goTo("experiments") // lint-ok: code, not shown
        }
    ]
}
