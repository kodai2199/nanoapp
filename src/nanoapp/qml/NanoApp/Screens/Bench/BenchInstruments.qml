pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Layouts
import NanoApp.Theme
import NanoApp.Controls
import NanoApp.Bridge
import NanoApp.Screens

// The instruments of this PC, one card each, and the tile that adds one. Reads `Bench`; what is asked of an
// instrument (connect, menu, remove) or of the bench (add) goes out as a signal and the screen decides.
ColumnLayout {
    id: root

    // A run has the instruments: what it would refuse "in-run" is shown disabled.
    required property bool inRun
    // The bridge's clock (`Bench.now()`): "Preparing the driver" counts from `since` on it.
    required property real now
    // The core finds no driver at all: the banners say so, there is nothing to show here.
    required property bool noDriver
    readonly property alias grid: grid
    readonly property Item cards: grid.cards
    readonly property QtObject tile: grid.tile

    signal activated(int index)
    signal removeAsked(int index)
    signal menuAsked(int index, point where)
    signal addRequested
    signal leftEdge
    signal downEdge

    visible: Bench.active && !root.noDriver
    spacing: Theme.space3

    AppLabel {
        text: qsTr("Instruments · this PC")
        role: "caps"
        Layout.fillWidth: true
    }
    AppCardGrid {
        id: grid
        objectName: "instrumentGrid"
        visible: Bench.active && !root.noDriver
        label: qsTr("Instruments")
        model: Bench.instruments
        keyRole: "name"  // lint-ok: the name of a field of the instrument, not text
        Layout.fillWidth: true
        minCardWidth: Theme.cardMinWidth - Theme.space4
        Layout.preferredHeight: contentHeight
        Layout.leftMargin: -margin
        Layout.rightMargin: -margin
        Layout.topMargin: -margin
        Layout.bottomMargin: -margin
        KeyNavigation.tab: null
        onActivated: index => root.activated(index)
        onRemoveRequested: index => {
            if (!root.inRun)
                root.removeAsked(index)
        }
        onMenuRequested: (index, where) => {
            if (root.inRun)
                return
            grid.currentIndex = index
            grid.forceActiveFocus(Qt.MouseFocusReason)
            root.menuAsked(index, where)
        }
        onLeftEdge: root.leftEdge()
        onDownEdge: root.downEdge()
        delegate: AppInstrumentCard {
            id: card

            required property var modelData

            objectName: "instrumentCard"
            name: modelData.name
            tag: modelData.simulated ? qsTr("Simulated") : ""
            badge: BenchWords.inRunTag(root.inRun)
            description: BenchWords.instrumentDescription(modelData)
            address: modelData.address
            status: modelData.status
            statusText: BenchWords.instrumentStatus(modelData, root.now)
            statusFull: BenchWords.instrumentStatusFull(modelData, root.now)
            statusNote: modelData.needs.length > 0 && (modelData.status === "bad" || modelData.problem !== "")
                ? BenchWords.needsText(modelData.needs) : ""
            channels: modelData.state === "connected" && modelData.channelKinds.length === 0 ? modelData.channels.map(item => item.split(":").pop()) : []
            actionText: modelData.state === "not reachable" || modelData.state === "not responding" ? qsTr("Try again") : ""
            hasMenu: !root.inRun
            fullWidth: modelData.state === "connected" && modelData.channelKinds.length > 0
            rows: Component {
                BenchChannelRows {
                    instrument: card.modelData
                    locked: root.inRun
                }
            }
            enabled: !root.inRun
            menuLabel: qsTr("Instrument menu")
            onActionClicked: Bench.connectInstrument(modelData.name)
        }
        trailing: AppDashedCard {
            objectName: "addInstrumentCard"
            text: qsTr("Add instrument")
            keys: [KeyLabels.ctrlI]
            enabled: !root.inRun
            // After a full-width card the tile is one line, as wide as it.
            implicitHeight: grid.trailingWide ? Theme.controlHeight + Theme.space4 : Theme.instrumentCardHeight
            onClicked: root.addRequested()
        }
    }
}
