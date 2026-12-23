pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Layouts
import NanoApp.Theme
import NanoApp.Controls
import NanoApp.Bridge

// The runs queue: what waits, in order, and how many. Reads `Queue` (the bridge owns the entries); it is there
// only while something waits or the queue is on. The list scrolls inside the card (the page never grows with
// it) and keeps the focus on a sensible entry when the entries change. `listed`: it is the body of the queue's
// drop-down (`QueueList`): no frame of its own, and shown whenever the drop-down is.
AppCard {
    id: root
    title: qsTr("Runs queue")
    padding: root.listed ? 0 : Theme.space4
    color: root.listed ? Theme.clear : Theme.surfaceCard
    border.width: root.listed ? 0 : Theme.borderWidth
    spacing: Theme.space3
    actions: [
        AppTag {
            id: countTag
                text: qsTr("%n waiting", "", Queue.waiting)
                tone: "neutral"
        }
    ]
    objectName: "queueCard"

    property bool listed: false
    property var entries: Queue.entries
    // The entry whose row has the focus (kept for the next list), and the one that gets it
    // when the rows are made again.
    property int focusedId: -1
    property int focusedIndex: -1
    property int wantId: -1
    property int tabIndex: 0
    property bool inside: false
    // The waiting runs chosen together (their ids, in queue order) as in the Runs list, and the run a
    // Shift click or Shift+arrow reaches from.
    property var chosen: []
    property int anchorId: -1
    readonly property Item focused: Window.window ? Window.window.activeFocusItem : null
    readonly property alias list: scroller
    readonly property alias countTag: countTag
    readonly property alias heldBlock: heldBlock
    readonly property alias heldText: heldText
    readonly property alias settlingText: settlingText
    readonly property alias heldLines: heldLines
    readonly property alias continueButton: continueButton
    readonly property alias clearButton: clearButton
    readonly property alias rows: repeater
    readonly property alias runQueueButton: runQueueButton
    readonly property alias clearDialog: clearDialog
    readonly property bool held: Queue.held.code !== undefined
    // The open experiment's declared parameters, for the words of a hold.
    property var parameters: []

    // The last entry went while the focus was on a row.
    signal emptied
    // "Repeat as a series…" was asked for these runs (ids).
    signal seriesRequested(var ids)
    // Focus the row of entry at `index` (its slot does it).
    signal focusRowAsked(int index)

    // "Clear the queue": asks first when more than one entry waits.
    function askClear() {
        if (Queue.waiting > 1)
            clearDialog.open()
        else
            Queue.clear()
    }

    // The number on the run's row at `index`: runs only, hold points skipped.
    function placeOf(index) {
        let count = 0
        for (let i = 0; i <= index && i < root.entries.length; i++) {
            if (root.entries[i].kind !== "hold")
                count++
        }
        return count
    }
    // The summary the run at `index` shows: the lines it was confirmed with. A series is confirmed per value, so
    // each run shows its own, whatever the run before it said.
    function summaryOf(index) {
        return root.entries[index]?.confirmation ?? []
    }
    // A row (or hold point) of entry `id` got or lost the focus.
    function rowFocus(item, id, index) {
        if (!item.activeFocus)
            return
        root.focusedId = id
        root.focusedIndex = index
        root.tabIndex = index
        root.reveal(item)
    }

    // A row of entry `id` was made: it takes the focus if it is the one that waited for it.
    function rowMade(item, id) {
        if (root.wantId === id) {
            root.wantId = -1
            Qt.callLater(() => item.forceActiveFocus(Qt.TabFocusReason))
        }
    }


    // Focus on row `index` of the list, if it is made.
    function focusRow(index) {
        root.focusRowAsked(index)
    }

    // The list shows row `row`: it scrolls just enough.
    function reveal(row) {
        const top = row.mapToItem(rows, 0, 0).y
        const bottom = top + row.height
        if (top < scroller.contentY)
            scroller.contentY = top
        else if (bottom > scroller.contentY + scroller.height)
            scroller.contentY = Math.min(Math.max(0, scroller.contentHeight - scroller.height), bottom - scroller.height)
    }

    // The runs, in queue order, between the entries `from` and `to` (ids).
    function runsBetween(from, to) {
        const a = root.entries.findIndex(item => item.id === from)
        const b = root.entries.findIndex(item => item.id === to)
        return root.entries.slice(Math.min(a, b), Math.max(a, b) + 1).filter(item => item.kind !== "hold").map(item => item.id)
    }

    // A click on the run at `index`: one, Ctrl (⌘) adds or takes away, Shift extends from where the last one was.
    function pick(index, modifiers) {
        const id = root.entries[index].id
        const from = root.anchorId >= 0 ? root.anchorId : id
        if (modifiers & Qt.ShiftModifier) {
            root.anchorId = from
            root.chosen = root.runsBetween(from, id)
        } else if (modifiers & Qt.ControlModifier) {
            const now = root.chosen.length === 0 && from !== id ? [from] : root.chosen.slice()
            const at = now.indexOf(id)
            if (at >= 0)
                now.splice(at, 1)
            else
                now.push(id)
            root.chosen = root.entries.filter(item => now.includes(item.id)).map(item => item.id)
            root.anchorId = id
        } else {
            root.chosen = []
            root.anchorId = id
        }
    }

    function chooseAll() {
        root.chosen = root.entries.filter(item => item.kind !== "hold").map(item => item.id)
    }

    // The runs an action on run `id` takes: the chosen ones when it is one of them, else it alone.
    function idsFor(id) {
        return root.chosen.includes(id) ? root.chosen : [id]
    }

    // The series the entry at `index` is in, "" for none: a hold point between two runs of a series is in it.
    function seriesOf(index) {
        const entry = root.entries[index]
        if (!entry)
            return ""
        if (entry.kind !== "hold")
            return entry.series?.id ?? ""
        const before = root.entries[index - 1]?.series?.id ?? ""
        return before !== "" && before === (root.entries[index + 1]?.series?.id ?? "") ? before : ""
    }

    // "Series 1 · step 3 of 30, 80 K": the series the run at `index` opens, as its first waiting run says it.
    function seriesText(index) {
        const entry = root.entries[index]
        const number = root.entries.map((item, at) => root.seriesOf(at)).filter((id, at, all) => id !== "" && all.indexOf(id) === at).indexOf(entry.series.id) + 1
        return qsTr("Series %1 · step %2 of %3, %4").arg(number).arg(entry.series.step).arg(entry.series.of)
            .arg(Format.quantity(entry.series.value.set, entry.series.value.unit))
    }

    // Focus moved by the arrows (without Alt): to the row before or after; with Shift the choice goes along.
    function step(by, extend) {
        const next = root.focusedIndex + by
        if (next < 0 || next >= root.entries.length)
            return false
        if (extend) {
            if (root.chosen.length === 0 || root.anchorId < 0)
                root.anchorId = root.focusedId
            root.chosen = root.runsBetween(root.anchorId, root.entries[next].id)
        } else {
            root.chosen = []
            root.anchorId = root.entries[next].id
        }
        root.focusRow(next)
        return true
    }

    onFocusedChanged: {
        const item = root.focused
        if (item === null)
            return
        if (Tree.holds(rows, item))
            root.inside = true
        else if (!Tree.holds(item, rows))
            root.inside = false
    }

    // The rows are made again with the entries: the row that had the focus (or the one now in
    // its place) takes it back.
    onEntriesChanged: {
        if (root.chosen.length > 0)
            root.chosen = root.chosen.filter(id => root.entries.some(item => item.id === id))
        if (!root.inside)
            return
        if (root.entries.length === 0) {
            root.emptied()
            return
        }
        const ids =root.entries.map(item => item.id)
        root.wantId = ids.includes(root.focusedId) ? root.focusedId
            : root.entries.length > 0 ? root.entries[Math.min(Math.max(root.focusedIndex, 0), root.entries.length - 1)].id : -1
    }

    // an empty queue shows only for the runs it starts itself (not while it waits for a run begun with Start)
    visible: root.listed || QueueWords.exists


    // A step of a series over the temperature waits for it ("Reaching 80 K: 79.6 K now"): Stop and
    // Hold work as they do between two runs.
    AppLabel {
        id: settlingText
        objectName: "queueSettlingText"
        visible: Messages.has(Queue.settling)
        text: Messages.said(Queue.settling)
        color: Theme.textSecondary
        wrap: true
        Layout.fillWidth: true
        Layout.minimumWidth: 0
    }

    // Why the queue waits, in amber, and the two ways on.
    ColumnLayout {
        id: heldBlock
        visible: root.held
        spacing: Theme.space2
        Layout.fillWidth: true
        Layout.minimumWidth: 0

        AppLabel {
            id: heldText
            objectName: "queueHeldText"
            text: root.held ? ExperimentWords.heldText(Queue.held, root.parameters, true) : ""
            textFormat: Text.RichText
            color: root.held && ExperimentWords.heldTone(Queue.held.code) === "danger" ? Theme.danger : Theme.warning
            wrap: true
            Layout.fillWidth: true
            Layout.minimumWidth: 0
        }
        // What a changed summary differs by, line by line (only for `confirm-changed`); a long list scrolls.
        AppScroller {
            id: heldScroller
            objectName: "queueHeldScroller"
            visible: heldLines.count > 0
            keyboardName: qsTr("What changed")
            contentHeight: heldColumn.implicitHeight
            Layout.fillWidth: true
            Layout.minimumWidth: 0
            Layout.preferredHeight: Math.min(heldColumn.implicitHeight, Theme.cardHeight)

            Connections {
                target: Queue
                function onHeldChanged() { heldScroller.contentY = 0 }
            }

            ColumnLayout {
                id: heldColumn
                width: heldScroller.width
                spacing: Theme.space2

                Repeater {
                    id: heldLines
                    model: root.held ? ExperimentWords.changedLines(Queue.held) : []

                    AppLabel {
                        required property string modelData
                        id: heldLine
                        objectName: "queueHeldLine"
                        quantity: modelData // plugin's words: never markup
                        role: "detail"
                        color: Theme.textSecondary
                        wrap: true
                        Layout.fillWidth: true
                        Layout.minimumWidth: 0
                    }
                }
            }
        }
        Flow {
            spacing: Theme.space2
            Layout.fillWidth: true
            Layout.minimumWidth: 0

            AppButton {
                id: continueButton
                objectName: "continueButton"
                text: qsTr("Continue")
                variant: root.held ? ExperimentWords.heldContinueVariant(Queue.held.code) : "plain"
                onClicked: Queue.proceed()
            }
            AppButton {
                id: clearButton
                text: qsTr("Clear the queue")
                onClicked: root.askClear()
            }
        }
    }

    AppScroller {
        id: scroller
        visible: root.entries.length > 0
        contentHeight: rows.implicitHeight
        Layout.fillWidth: true
        Layout.minimumWidth: 0
        Layout.preferredHeight: Math.min(rows.implicitHeight, Theme.cardHeight * 2)

        ColumnLayout {
            id: rows
            width: scroller.width
            spacing: Theme.space1

            // A row's arrows (without Alt) go to its neighbours.
            Keys.onUpPressed: event => event.accepted = root.step(-1, (event.modifiers & Qt.ShiftModifier) !== 0)
            Keys.onDownPressed: event => event.accepted = root.step(1, (event.modifiers & Qt.ShiftModifier) !== 0)
            // Ctrl+A chooses every waiting run
            Keys.onPressed: event => {
                if (event.key === Qt.Key_A && (event.modifiers & Qt.ControlModifier)) {
                    root.chooseAll()
                    event.accepted = true
                }
            }

            Repeater {
                id: repeater
                model: root.entries
                // A run is a row, a hold point a divider; the focus things are the same for both.
                delegate: Item {
                    id: slot
                    required property var modelData
                    required property int index
                    // the row or hold point this slot holds
                    readonly property Item row: body.item as Item
                    readonly property bool hold: slot.modelData.kind === "hold"
                    // the series this slot is in; a heading above where it opens, the band goes on while it does
                    readonly property string series: root.seriesOf(slot.index)
                    readonly property bool opens: slot.series !== "" && root.seriesOf(slot.index - 1) !== slot.series
                    readonly property bool goesOn: slot.series !== "" && root.seriesOf(slot.index + 1) === slot.series
                    readonly property alias heading: heading
                    implicitHeight: inner.implicitHeight
                    Layout.fillWidth: true
                    Layout.minimumWidth: 0

                    Connections {
                        target: root
                        function onFocusRowAsked(index) {
                            if (index === slot.index)
                                slot.row?.forceActiveFocus(Qt.TabFocusReason)
                        }
                    }
                    // the band of a series, down the left of its heading and rows
                    Rectangle {
                        visible: slot.series !== ""
                        width: Theme.focusWidth * 2
                        height: slot.height + (slot.goesOn ? rows.spacing : 0)
                        radius: width / 2
                        color: Theme.accent
                    }
                    ColumnLayout {
                        id: inner
                        x: slot.series !== "" ? Theme.focusWidth * 2 + Theme.space2 : 0
                        width: slot.width - inner.x
                        spacing: Theme.space1

                        AppQueueSeries {
                            id: heading
                            objectName: "seriesHeading"
                            visible: slot.opens
                            text: slot.opens ? root.seriesText(slot.index) : ""
                            onRemoveRequested: Queue.removeSeries(slot.series)
                        }
                        Loader {
                            id: body
                            sourceComponent: slot.hold ? holdPoint : runRow
                            Layout.fillWidth: true
                            Layout.minimumWidth: 0
                        }
                    }

                    Component {
                        id: runRow
                        AppQueueRow {
                            id: row
                            onMoveRequested: by => Queue.move(slot.modelData.id, by)
                            onRemoveRequested: Queue.remove(slot.modelData.id)
                            onEditRequested: Queue.edit(slot.modelData.id)
                            onSeriesRequested: root.seriesRequested(root.idsFor(slot.modelData.id))
                            onClicked: root.pick(slot.index, row.clickModifiers)
                            onHoldRequested: row.holdAbove ? Queue.removeHold(slot.modelData.id) : Queue.addHold(slot.modelData.id)
                            position: root.placeOf(slot.index)
                            selected: root.chosen.includes(slot.modelData.id)
                            marked: root.chosen.length > 1 && row.selected
                            holdAbove: slot.index > 0 && root.entries[slot.index - 1]?.kind === "hold"
                            experiment: slot.modelData.title
                            parameters: ExperimentWords.differs(slot.modelData.differs)
                            tagText: slot.modelData.next ? qsTr("next") : ""
                            confirmation: root.summaryOf(slot.index)
                            // one Tab stop for the whole list: the row it
                            activeFocusOnTab: slot.index === root.tabIndex
                            onActiveFocusChanged: root.rowFocus(row, slot.modelData.id, slot.index)
                            Component.onCompleted: root.rowMade(row, slot.modelData.id)
                        }
                    }
                    Component {
                        id: holdPoint
                        AppQueueHold {
                            id: point
                            onMoveRequested: by => Queue.move(slot.modelData.id, by)
                            onRemoveRequested: Queue.remove(slot.modelData.id)
                            activeFocusOnTab: slot.index === root.tabIndex
                            onActiveFocusChanged: root.rowFocus(point, slot.modelData.id, slot.index)
                            Component.onCompleted: root.rowMade(point, slot.modelData.id)
                        }
                    }
                }
            }
        }
    }
    AppButton {
        id: runQueueButton
        objectName: "runQueueButton"
        visible: !Queue.on && !Run.view.busy && Queue.waiting > 0
        text: qsTr("Run the queue")
        variant: "accent"
        keys: [KeyLabels.enter]
        Layout.alignment: Qt.AlignLeft
        onClicked: Queue.run()
    }

    AppConfirmDialog {
        id: clearDialog
        spacing: Theme.space3
    title: qsTr("Clear the queue?")
        message: qsTr("%n run(s) waiting will be dropped.", "", Queue.waiting)
        confirmText: qsTr("Clear the queue")
        cancelText: qsTr("Keep it")
        danger: true
        onConfirmed: Queue.clear()
    }
}
