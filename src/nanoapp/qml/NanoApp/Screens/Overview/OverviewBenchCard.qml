pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Layouts
import NanoApp.Theme
import NanoApp.Controls
import NanoApp.Bridge
import NanoApp.Screens

// The Bench card: what the bench holds (or the first step, on a new project), its roles, and Zero / Open bench.
OverviewCard {
    id: root
    required property OverviewState info
    // The screen's Tab order: where Tab (by 1) and Shift+Tab (by -1) go from an item.
    required property var neighbour
    // The channels wired to a label, one row each: the label, the channel and the limits it has.
    readonly property var wired: Bench.instruments.reduce((all, item) => all.concat((item.channelKinds ?? []).filter(one => one.wiredTo !== "").map(one => {
        const limits = BenchWords.limitsLine(one.limits)
        return { label: one.wiredTo, line: qsTr("%1 · %2").arg(BenchWords.channelName(item.name + ":" + one.name)).arg(limits !== "" ? limits : qsTr("No limits")) }
    })), [])
    readonly property alias zeroButton: benchZero
    readonly property alias openButton: benchOpen
    // What Enter does here, in words.
    readonly property string actionText: benchZero.visible ? benchZero.text : benchOpen.text

    // A section is wanted ("bench").
    signal goTo(string section)

    KeyNavigation.tab: root.neighbour(root, 1)
    KeyNavigation.backtab: root.neighbour(root, -1)
    objectName: "benchCard"
    title: root.info.benchLive ? qsTr("Bench") : OverviewWords.stepTitle(1)
    iconName: "cable"
    number: root.info.benchLive ? 0 : 1
    ringed: root.info.stepNow === 1
    keyName: "1"
    help: OverviewWords.fit("bench") // lint-ok: code, not shown

    AppLabel {
        objectName: "benchStep"
        visible: !root.info.benchLive
        text: OverviewWords.stepText(1)
        wrap: true
        Layout.fillWidth: true
    }
    AppStateDot {
        objectName: "benchState"
        status: root.info.benchLive ? root.info.benchLine.tone : "warn"
        text: root.info.benchLive ? root.info.benchLine.text : OverviewWords.noInstruments()
        Layout.fillWidth: true
    }
    Repeater {
        model: root.info.benchLive ? Bench.instruments : []
        RowLayout {
            id: instrument
            required property var modelData
            objectName: "benchInstrument"
            spacing: Theme.space2
            Layout.fillWidth: true
            AppLabel {
                text: instrument.modelData.name
                role: "strong"
                Layout.alignment: Qt.AlignTop
            }
            // The driver and how it is wraps onto a second line rather than being cut.
            AppLabel {
                text: qsTr("%1 · %2").arg(BenchWords.instrumentDescription(instrument.modelData)).arg(BenchWords.instrumentStatus(instrument.modelData, Bench.now()))
                role: "detail"
                wrap: true
                Layout.fillWidth: true
                Layout.preferredWidth: 0
                Layout.minimumWidth: 0
            }
        }
    }
    AppLabel {
        visible: root.info.benchLive && root.wired.length > 0
        text: BenchWords.stepTitle("channels") // lint-ok: code, not shown
        role: "caps"
        color: Theme.textMuted
        Layout.topMargin: Theme.space1
    }
    Repeater {
        model: root.info.benchLive ? root.wired : []
        RowLayout {
            id: roleRow
            required property var modelData
            objectName: "benchChannel"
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
            id: benchZero
            KeyNavigation.tab: root.neighbour(benchZero, 1)
            KeyNavigation.backtab: root.neighbour(benchZero, -1)
            objectName: "benchZero"
            visible: root.info.benchLive && root.info.benchLine.action === "zero"
            text: ExperimentWords.actionText("zero") // lint-ok: code, not shown
            small: true
            variant: "accent"
            onClicked: Bench.zero()
        },
        AppButton {
            id: benchOpen
            KeyNavigation.tab: root.neighbour(benchOpen, 1)
            KeyNavigation.backtab: root.neighbour(benchOpen, -1)
            objectName: "benchOpen"
            text: qsTr("Open bench")
            small: true
            variant: (root.info.step === "bench" || !root.info.benchLive) && !benchZero.visible ? "accent" : "plain"
            keys: variant === "accent" ? [KeyLabels.enter] : []
            onClicked: root.goTo("bench") // lint-ok: code, not shown
        }
    ]
}
