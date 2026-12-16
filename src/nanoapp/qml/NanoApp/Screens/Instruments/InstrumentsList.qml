pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Layouts
import NanoApp.Theme
import NanoApp.Controls
import NanoApp.Bridge
import NanoApp.Screens

// The instruments of this PC, one card each, and the tile that adds one. Reads `Instruments`; what is asked of an
// instrument (connect, menu, remove) or of the instruments (add) goes out as a signal and the screen decides.
ColumnLayout {
    id: root

    // A run has the instruments: what it would refuse "in-run" is shown disabled.
    required property bool inRun
    // The bridge's clock (`Instruments.now()`): "Preparing the driver" counts from `since` on it.
    required property real now
    // The core finds no driver at all: the banners say so, there is nothing to show here.
    required property bool noDriver
    readonly property alias grid: grid
    readonly property alias titleLabel: titleLabel
    readonly property alias countsLabel: countsLabel
    readonly property alias emptyCard: empty
    readonly property alias emptyAdd: emptyAdd
    readonly property alias emptyFind: emptyFind
    // The last stop when there is no instrument: the empty card's second button.
    readonly property Item emptyLast: emptyFind
    // "2 connected · 3 channels": what the section line adds to its title.
    readonly property string counts: qsTr("%n connected", "", Instruments.instruments.filter(item => item.state === "connected").length)
        + " · " + qsTr("%n channel(s)", "", Instruments.instruments.reduce((sum, item) => sum + item.channelKinds.length, 0))
    readonly property Item cards: grid.cards

    signal activated(int index)
    signal removeAsked(int index)
    signal menuAsked(int index, point where)
    signal addRequested
    signal findRequested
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
        const now = Instruments.instruments.map(item => ({ name: item.name }))
        if (JSON.stringify(now) !== JSON.stringify(root.names))
            root.names = now
    }

    visible: Instruments.active && !root.noDriver
    spacing: Theme.space3
    Component.onCompleted: root.syncNames()

    Connections {
        target: Instruments
        function onInstrumentsChanged() {
            root.syncNames()
        }
    }

    // The section line: "Instruments · 2 connected · 3 channels".
    RowLayout {
        visible: Instruments.instruments.length > 0
        spacing: Theme.space2
        Layout.fillWidth: true

        AppLabel {
            id: titleLabel

            objectName: "instrumentsTitle"
            text: qsTr("Instruments")
            role: "card"
        }
        AppLabel {
            id: countsLabel

            objectName: "instrumentCounts"
            text: root.counts
            role: "detail"
            Layout.fillWidth: true
        }
    }
    AppLabel {
        objectName: "wiredHint"
        visible: Instruments.instruments.length > 0
        text: qsTr("“Wired to” is your own word for what a channel is connected to, typed once (empty means the channel's name). Experiments offer channels by it. The limits belong to the channel because they protect what is wired to it.")
        role: "detail"
        wrap: true
        Layout.fillWidth: true
    }
    AppCardGrid {
        id: grid
        objectName: "instrumentGrid"
        visible: Instruments.active && !root.noDriver && Instruments.instruments.length > 0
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
            // What the instruments say of this instrument, kept through every new view (the model changes only when an
            // instrument comes or goes, so a card and what is typed in its fields live on).
            readonly property string key: card.modelData ? card.modelData.name : ""
            property var shown: Instruments.instruments.find(item => item.name === card.key) ?? card.modelData ?? InstrumentsWords.blankInstrument
            // What a card going away still reads: its instrument is gone and the model gives an empty object.
            readonly property var safe: card.shown && card.shown.needs !== undefined ? card.shown : InstrumentsWords.blankInstrument

            function take(): void {
                const found = Instruments.instruments.find(item => item.name === card.key)
                if (found)
                    card.shown = found
            }

            Connections {
                target: Instruments
                function onInstrumentsChanged() {
                    card.take()
                }
            }


            name: card.key
            tag: card.safe.simulated ? qsTr("Simulated") : ""
            badge: InstrumentsWords.inRunTag(root.inRun)
            description: InstrumentsWords.instrumentDescription(card.safe)
            address: card.safe.address
            status: card.safe.status
            statusText: InstrumentsWords.instrumentState(card.safe, root.now)
            reason: InstrumentsWords.instrumentReason(card.safe)
            statusFull: InstrumentsWords.instrumentStatusFull(card.safe, root.now)
            statusNote: card.safe.needs.length > 0 && (card.safe.status === "bad" || Messages.has(card.safe.problem))
                ? InstrumentsWords.needsText(card.safe.needs) : ""
            actionText: InstrumentsWords.instrumentAction(card.safe)
            hasMenu: !root.inRun
            fullWidth: true
            // Every channel shows, connected or not: the driver declares them.
            rows: card.safe.channelKinds.length > 0 ? channelRows : null
            Component {
                id: channelRows

                InstrumentsChannelRows {
                    instrument: card.safe
                    locked: root.inRun
                }
            }
            enabled: !root.inRun
            menuLabel: qsTr("Instrument menu")
            onActionClicked: card.safe.state === "connecting" || card.safe.state === "preparing"
                ? Instruments.disconnectInstrument(card.key) : Instruments.connectInstrument(card.key)
        }
    }

    // No instrument yet: an empty card that says so and offers the two ways in.
    Rectangle {
        id: empty

        objectName: "noInstruments"
        visible: Instruments.active && !root.noDriver && Instruments.instruments.length === 0
        radius: Theme.radiusLarge
        color: Theme.surfaceCard
        border.width: Theme.borderWidth
        border.color: Theme.divider
        implicitHeight: emptyColumn.implicitHeight + Theme.space5 * 2
        Layout.fillWidth: true

        ColumnLayout {
            id: emptyColumn

            anchors.fill: parent
            anchors.margins: Theme.space5
            spacing: Theme.space3

            AppLabel {
                text: qsTr("No instrument yet")
                role: "card"
            }
            AppLabel {
                objectName: "noInstrumentsHint"
                text: qsTr("An instrument is a device that NanoApp talks to, such as a source meter. Add one by its address, or let NanoApp look for the ones it can reach.")
                role: "detail"
                wrap: true
                Layout.fillWidth: true
            }
            RowLayout {
                spacing: Theme.space3

                AppButton {
                    id: emptyAdd

                    objectName: "emptyAdd"
                    text: qsTr("Add instrument")
                    variant: "accent"
                    keys: [KeyLabels.ctrlI]
                    enabled: !root.inRun && Instruments.active  // the add sheet needs the instruments open; the status line says "Opening…"
                    KeyNavigation.tab: emptyFind
                    onClicked: root.addRequested()
                }
                AppButton {
                    id: emptyFind

                    objectName: "emptyFind"
                    text: qsTr("Find instruments")
                    enabled: !root.inRun
                    KeyNavigation.backtab: emptyAdd
                    onClicked: root.findRequested()
                }
            }
        }
    }
}
