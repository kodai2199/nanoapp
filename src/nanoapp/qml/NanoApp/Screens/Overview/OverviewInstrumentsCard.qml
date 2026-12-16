pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Layouts
import NanoApp.Theme
import NanoApp.Controls
import NanoApp.Bridge
import NanoApp.Screens

// The Instruments card: what the instruments hold (or the first step, on a new project), its roles, and Zero / Open instruments.
OverviewCard {
    id: root
    required property OverviewState info
    // The screen's Tab order: where Tab (by 1) and Shift+Tab (by -1) go from an item.
    required property var neighbour
    // The channels wired to a label, one row each: the label, the channel and the limits it has.
    readonly property var wired: Instruments.instruments.reduce((all, item) => all.concat((item.channelKinds ?? []).filter(one => one.wiredTo !== "").map(one => {
        const limits = InstrumentsWords.limitsLine(one.limits)
        return { label: one.wiredTo, line: qsTr("%1 · %2").arg(InstrumentsWords.channelName(item.name + ":" + one.name)).arg(limits !== "" ? limits : qsTr("No limits")) }
    })), [])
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
    Repeater {
        model: root.info.instrumentsLive ? Instruments.instruments : []
        RowLayout {
            id: instrument
            required property var modelData
            objectName: "instrumentsInstrument"
            spacing: Theme.space2
            Layout.fillWidth: true
            AppLabel {
                text: instrument.modelData.name
                role: "strong"
                Layout.alignment: Qt.AlignTop
            }
            // The driver and how it is wraps onto a second line rather than being cut.
            AppLabel {
                text: qsTr("%1 · %2").arg(InstrumentsWords.instrumentDescription(instrument.modelData)).arg(InstrumentsWords.instrumentStatus(instrument.modelData, Instruments.now()))
                role: "detail"
                wrap: true
                Layout.fillWidth: true
                Layout.preferredWidth: 0
                Layout.minimumWidth: 0
            }
        }
    }
    AppLabel {
        visible: root.info.instrumentsLive && root.wired.length > 0
        text: InstrumentsWords.stepTitle("channels") // lint-ok: code, not shown
        role: "caps"
        color: Theme.textMuted
        Layout.topMargin: Theme.space1
    }
    Repeater {
        model: root.info.instrumentsLive ? root.wired : []
        RowLayout {
            id: roleRow
            required property var modelData
            objectName: "instrumentsChannel"
            spacing: Theme.space2
            Layout.fillWidth: true
            AppLabel {
                text: roleRow.modelData.label
                role: "strong"
                Layout.alignment: Qt.AlignTop
            }
            // the limits are long: they wrap onto a second line rather than being cut
            AppLabel {
                text: roleRow.modelData.line
                role: "detail"
                wrap: true
                Layout.fillWidth: true
                Layout.preferredWidth: 0
                Layout.minimumWidth: 0
            }
        }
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
