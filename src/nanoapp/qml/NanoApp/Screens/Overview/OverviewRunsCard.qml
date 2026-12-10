pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Layouts
import NanoApp.Theme
import NanoApp.Controls
import NanoApp.Bridge
import NanoApp.Screens

// The Runs card: the run going and the latest runs (or the third step), and Show run / Open runs.
OverviewCard {
    id: root
    required property OverviewState info
    // The screen's Tab order: where Tab (by 1) and Shift+Tab (by -1) go from an item.
    required property var neighbour
    readonly property alias showButton: showRun
    readonly property alias openButton: openRuns
    // What Enter does here, in words.
    readonly property string actionText: showRun.visible ? showRun.text : qsTr("Open runs")

    // A section is wanted ("runs").
    signal goTo(string section)
    // The run going is to be shown (its page).
    signal showRunAsked

    KeyNavigation.tab: root.neighbour(root, 1)
    KeyNavigation.backtab: root.neighbour(root, -1)
    objectName: "runsCard"
    title: root.info.hasRuns ? qsTr("Runs") : OverviewWords.stepTitle(3)
    iconName: "list"
    number: root.info.hasRuns ? 0 : 3
    dimmed: root.info.stepNow !== 0
    keyName: "3"
    help: OverviewWords.fit("run") // lint-ok: code, not shown

    AppLabel {
        objectName: "runsStep"
        visible: !root.info.hasRuns
        text: OverviewWords.stepText(3)
        wrap: true
        Layout.fillWidth: true
    }
    Rectangle {
        objectName: "runsPlaceholder"
        visible: !root.info.hasRuns
        color: Theme.clear
        radius: Theme.radiusMedium
        border.width: Theme.borderWidth
        border.color: Theme.dividerStrong
        implicitHeight: bars.implicitHeight + Theme.space3 * 2
        Layout.fillWidth: true
        Column {
            id: bars
            anchors.fill: parent
            anchors.margins: Theme.space3
            spacing: Theme.space2 - Theme.space1 / 2
            Repeater {
                model: [0.8, 0.6, 0.7]
                Rectangle {
                    required property real modelData
                    width: bars.width * modelData
                    height: Theme.space2
                    radius: Theme.space1 / 2
                    color: Theme.surfaceSunken
                }
            }
        }
    }
    AppStateDot {
        id: runsStateDot
        objectName: "runsState"
        visible: root.info.hasRuns
        status: root.info.going ? "accent" : "idle"
        text: OverviewWords.runLine(Run.busy, Run.runName !== "" ? qsTr("%1 · %2").arg(Run.runName).arg(root.info.runExperiment) : root.info.runExperiment, Run.remaining, Queue.waiting, Run.state === "paused")
        Layout.fillWidth: true
    }
    AppLabel {
        visible: root.info.hasRuns && Runs.latest.length > 0
        text: qsTr("Latest runs")
        role: "caps"
        color: Theme.textMuted
        Layout.topMargin: Theme.space1
    }
    Repeater {
        model: root.info.hasRuns ? Runs.latest : []
        RowLayout {
            id: runRow
            required property var modelData
            // what names the run: its name, else its sample, else its experiment (never an empty row)
            readonly property string label: runRow.modelData.name || runRow.modelData.sample
                || runRow.modelData.experiment || qsTr("Run")
            objectName: "latestRun"
            spacing: Theme.space2
            Layout.fillWidth: true
            // the card gives the width: the row's texts never widen it (no layout loop)
            Layout.preferredWidth: 0
            AppLabel {
                objectName: "latestRunName"
                text: runRow.label
                role: "strong"
                // Runs of one experiment share the start of their names (and tell apart by the end): the middle goes.
                elide: Text.ElideMiddle
                Layout.maximumWidth: Math.round(runsStateDot.width * 0.5)  // half the card, read off a sibling
            }
            AppLabel {
                text: runRow.label === runRow.modelData.experiment ? "" : runRow.modelData.experiment
                role: "detail"
                elide: Text.ElideRight
                Layout.fillWidth: true
                Layout.minimumWidth: 0
            }
            AppLabel {
                text: Format.day(runRow.modelData.when, false, Language.language)
                role: "detail"
                color: Theme.textMuted
            }
        }
    }
    footer: [
        AppButton {
            id: showRun
            KeyNavigation.tab: root.neighbour(showRun, 1)
            KeyNavigation.backtab: root.neighbour(showRun, -1)
            objectName: "showRun"
            visible: root.info.going
            text: qsTr("Show the run")
            small: true
            variant: "accent"
            keys: root.info.step === "show" ? [KeyLabels.enter] : []
            onClicked: root.showRunAsked()
        },
        AppButton {
            id: openRuns
            KeyNavigation.tab: root.neighbour(openRuns, 1)
            KeyNavigation.backtab: root.neighbour(openRuns, -1)
            objectName: "openRuns"
            visible: root.info.hasRuns
            text: qsTr("Open runs")
            small: true
            onClicked: root.goTo("runs") // lint-ok: code, not shown
        }
    ]
}
