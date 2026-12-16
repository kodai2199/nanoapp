pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Layouts
import NanoApp.Theme
import NanoApp.Controls
import NanoApp.Bridge
import NanoApp.Screens

// The Instruments card: the state line and the counts (or the first step, on a new project), and Zero / Open instruments.
OverviewCard {
    id: root
    required property OverviewState info
    // The screen's Tab order: where Tab (by 1) and Shift+Tab (by -1) go from an item.
    required property var neighbour
    readonly property alias zeroButton: instrumentsZero
    readonly property alias openButton: instrumentsOpen
    // What Enter does here, in words.
    readonly property string actionText: instrumentsZero.visible ? instrumentsZero.text : instrumentsOpen.text

    // A section is wanted ("instruments").
    signal goTo(string section)

    KeyNavigation.tab: root.neighbour(root, 1)
    KeyNavigation.backtab: root.neighbour(root, -1)
    objectName: "instrumentsCard"
    title: root.info.instrumentsLive ? qsTr("Instruments") : OverviewWords.stepTitle(1)
    iconName: "cable"
    number: root.info.instrumentsLive ? 0 : 1
    ringed: root.info.stepNow === 1
    keyName: "1"
    help: OverviewWords.fit("instruments") // lint-ok: code, not shown

    AppLabel {
        objectName: "instrumentsStep"
        visible: !root.info.instrumentsLive
        text: OverviewWords.stepText(1)
        wrap: true
        Layout.fillWidth: true
    }
    AppStateDot {
        objectName: "instrumentsState"
        status: root.info.instrumentsLive ? root.info.instrumentsLine.tone : "warn"
        text: root.info.instrumentsLive ? root.info.instrumentsLine.text : OverviewWords.noInstruments()
        Layout.fillWidth: true
    }
    AppLabel {
        objectName: "instrumentsCounts"
        visible: root.info.instrumentsLive && Instruments.instruments.length > 0
        text: InstrumentsWords.counts(Instruments.instruments)
        role: "detail"
        color: Theme.textMuted
        elide: Text.ElideRight
        Layout.fillWidth: true
    }
    footer: [
        AppButton {
            id: instrumentsZero
            KeyNavigation.tab: root.neighbour(instrumentsZero, 1)
            KeyNavigation.backtab: root.neighbour(instrumentsZero, -1)
            objectName: "instrumentsZero"
            visible: root.info.instrumentsLive && root.info.instrumentsLine.action === "zero"
            text: ExperimentWords.actionText("zero") // lint-ok: code, not shown
            small: true
            variant: "accent"
            onClicked: Instruments.zero()
        },
        AppButton {
            id: instrumentsOpen
            KeyNavigation.tab: root.neighbour(instrumentsOpen, 1)
            KeyNavigation.backtab: root.neighbour(instrumentsOpen, -1)
            objectName: "instrumentsOpen"
            text: qsTr("Open instruments")
            small: true
            variant: (root.info.step === "instruments" || !root.info.instrumentsLive) && !instrumentsZero.visible ? "accent" : "plain"
            keys: variant === "accent" ? [KeyLabels.enter] : []
            onClicked: root.goTo("instruments") // lint-ok: code, not shown
        }
    ]
}
