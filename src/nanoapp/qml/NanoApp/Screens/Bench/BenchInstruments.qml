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

    // A "Wired to" box's list is open (`item`: the focused item): its keys are the only ones that act.
    function choosing(item: Item): bool {
        const part = "listOpen" // lint-ok: a member name, not text
        for (let found = item; found; found = found.parent) {
            if (found.objectName === "wiredBox")
                return found[part]
        }
        return false
    }

    function usable(item: Item): bool {
        return item && item.visible && item.enabled
    }

    // The controls of the channel rows of card `index`, in Tab order.
    function stopsOf(index: int): var {
        const rows = "rowsItem" // lint-ok: a member name, not text
        const call = "stops" // lint-ok: a member name, not text
        const card = grid.cardAt(index)
        const lines = card ? card[rows] : null
        return lines ? lines[call]() : []
    }

    // The last control of any card, or null.
    function lastStop(): var {
        for (let i = grid.count - 1; i >= 0; i--) {
            const stops = root.stopsOf(i)
            for (let j = stops.length - 1; j >= 0; j--) {
                if (root.usable(stops[j]))
                    return stops[j]
            }
        }
        return null
    }

    // Down from the grid: the first control of the current card.
    function focusBelow(): void {
        root.stopsOf(grid.currentIndex).find(item => root.usable(item))?.forceActiveFocus(Qt.TabFocusReason)
    }

    // The cards by name: this changes only when an instrument comes, goes or moves.
    property var names: []

    function syncNames(): void {
        const now = Bench.instruments.map(item => ({ name: item.name }))
        if (JSON.stringify(now) !== JSON.stringify(root.names))
            root.names = now
    }

    visible: Bench.active && !root.noDriver
    spacing: Theme.space3
    Component.onCompleted: root.syncNames()

    Connections {
        target: Bench
        function onInstrumentsChanged() {
            root.syncNames()
        }
    }

    AppLabel {
        text: qsTr("Instruments")
        role: "caps"
        Layout.fillWidth: true
    }
    AppLabel {
        objectName: "wiredHint"
        text: qsTr("“Wired to” is your own word for what a channel is connected to, typed once (empty means the channel's name). Experiments offer channels by it. The limits belong to the channel because they protect what is wired to it.")
        role: "detail"
        wrap: true
        Layout.fillWidth: true
    }
    AppCardGrid {
        id: grid
        objectName: "instrumentGrid"
        visible: Bench.active && !root.noDriver
        label: qsTr("Instruments")
        model: root.names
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
            // What the bench says of this instrument, kept through every new view (the model changes only when an
            // instrument comes or goes, so a card and what is typed in its fields live on).
            readonly property string key: card.modelData ? card.modelData.name : ""
            property var shown: Bench.instruments.find(item => item.name === card.key) ?? card.modelData ?? BenchWords.blankInstrument
            // What a card going away still reads: its instrument is gone and the model gives an empty object.
            readonly property var safe: card.shown && card.shown.needs !== undefined ? card.shown : BenchWords.blankInstrument

            function take(): void {
                const found = Bench.instruments.find(item => item.name === card.key)
                if (found)
                    card.shown = found
            }

            Connections {
                target: Bench
                function onInstrumentsChanged() {
                    card.take()
                }
            }


            name: card.key
            tag: card.safe.simulated ? qsTr("Simulated") : ""
            badge: BenchWords.inRunTag(root.inRun)
            description: BenchWords.instrumentDescription(card.safe)
            address: card.safe.address
            status: card.safe.status
            statusText: BenchWords.instrumentStatus(card.safe, root.now)
            statusFull: BenchWords.instrumentStatusFull(card.safe, root.now)
            statusNote: card.safe.needs.length > 0 && (card.safe.status === "bad" || Messages.has(card.safe.problem))
                ? BenchWords.needsText(card.safe.needs) : ""
            channels: card.safe.state === "connected" && card.safe.channelKinds.length === 0 ? card.safe.channels.map(item => item.split(":").pop()) : []
            actionText: card.safe.state === "not reachable" || card.safe.state === "not responding" ? qsTr("Try again") : ""
            hasMenu: !root.inRun
            fullWidth: card.safe.state === "connected" && card.safe.channelKinds.length > 0
            rows: Component {
                BenchChannelRows {
                    instrument: card.safe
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
