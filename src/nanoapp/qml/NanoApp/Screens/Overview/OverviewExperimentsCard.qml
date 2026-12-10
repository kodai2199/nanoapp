pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Layouts
import NanoApp.Theme
import NanoApp.Controls
import NanoApp.Bridge
import NanoApp.Screens

// The Experiments card: the last experiment with its parameters (or the second step), and Use parameters / Choose experiment.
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
        objectName: "experimentsStep"
        visible: !root.info.hasRuns
        text: OverviewWords.stepText(2)
        wrap: true
        Layout.fillWidth: true
    }
    AppLabel {
        visible: root.info.hasRuns && root.info.offer !== undefined
        text: ExperimentWords.lastRun()
        role: "caps"
        color: Theme.textMuted
    }
    AppLabel {
        objectName: "experimentName"
        visible: root.info.hasRuns && root.info.offer !== undefined
        text: root.info.offer?.name ?? ""
        role: "name"
        elide: Text.ElideRight
        Layout.fillWidth: true
    }
    AppStateDot {
        id: experimentState
        objectName: "experimentState"
        readonly property var line: root.info.offer !== undefined ? ExperimentWords.status(root.info.offer, Date.now() / 1000, ExperimentWords.finished(Run.busy, Run.state)) : ({ tone: "idle", text: "" })
        visible: root.info.hasRuns && root.info.offer !== undefined
        status: experimentState.line.tone
        text: experimentState.line.text
        Layout.fillWidth: true
    }
    Flow {
        objectName: "experimentChips"
        visible: root.info.hasRuns && root.info.offer !== undefined
        spacing: Theme.space2 - Theme.space1 / 2
        Layout.fillWidth: true
        Repeater {
            model: {
                const last = Experiments.lastParameters
                const parts = RunWords.parameterParts(last.values, Experiments.offers, root.info.offer?.name ?? "")
                if ((last.sample ?? "") !== "")
                    parts.push(qsTr("sample %1").arg(last.sample))
                return parts
            }
            Rectangle {
                id: chip
                required property string modelData
                objectName: "experimentChip"
                implicitWidth: Math.min(chipText.implicitWidth + Theme.space2 * 2, root.availableWidth)
                implicitHeight: chipText.implicitHeight + Theme.space1
                radius: Theme.radiusSmall
                color: Theme.surfaceSunken
                border.width: Theme.borderWidth
                border.color: Theme.divider
                AppLabel {
                    id: chipText
                    anchors.centerIn: parent
                    width: parent.width - Theme.space2
                    text: chip.modelData
                    role: "detail"
                    color: Theme.textSecondary
                    elide: Text.ElideRight
                }
            }
        }
    }
    AppLabel {
        objectName: "experimentsCount"
        text: ExperimentWords.count(Experiments.offers)
        role: "detail"
        color: Theme.textMuted
        wrap: true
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
