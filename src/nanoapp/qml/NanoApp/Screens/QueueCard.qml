pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Layouts
import NanoApp.Theme
import NanoApp.Controls
import NanoApp.Bridge

// The queue under the form: what waits, in order, and how many. Reads `Queue` (the bridge
// owns the entries); it is there only while something waits or the queue is on. The list
// scrolls inside the card (the page never grows with it) and keeps the focus on a sensible
// entry when the entries change.
AppCard {
    id: root
    title: qsTr("Queue")
    spacing: Theme.space3
    actions: [
        AppTag {
            id: countTag
            objectName: "queueCount"
                text: qsTr("%n waiting", "", Queue.waiting)
                tone: "neutral"
        }
    ]
    objectName: "queueCard"

    property var entries: Queue.entries
    // The entry whose row has the focus (kept for the next list), and the one that gets it
    // when the rows are made again.
    property int focusedId: -1
    property int focusedIndex: -1
    property int wantId: -1
    property int tabIndex: 0
    property bool inside: false
    readonly property Item focused: Window.window ? Window.window.activeFocusItem : null
    readonly property alias list: scroller
    readonly property alias countTag: countTag
    readonly property alias heldBlock: heldBlock
    readonly property alias heldText: heldText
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

    function within(outer, inner) {
        for (let found = inner; found; found = found.parent) {
            if (found === outer)
                return true
        }
        return false
    }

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
        root.reveal(item.parent)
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
        const row = (repeater.itemAt(index) as Loader)?.item
        if (row)
            row.forceActiveFocus(Qt.TabFocusReason)
    }

    // The list shows row `row`: it scrolls just enough.
    function reveal(row) {
        const top = row.y
        const bottom = top + row.height
        if (top < scroller.contentY)
            scroller.contentY = top
        else if (bottom > scroller.contentY + scroller.height)
            scroller.contentY = Math.min(Math.max(0, scroller.contentHeight - scroller.height), bottom - scroller.height)
    }

    // Focus moved by the arrows (without Alt): to the row before or after.
    function step(by) {
        const next = root.focusedIndex + by
        if (next < 0 || next >= root.entries.length)
            return false
        root.focusRow(next)
        return true
    }

    onFocusedChanged: {
        const item = root.focused
        if (item === null)
            return
        if (root.within(rows, item))
            root.inside = true
        else if (!root.within(item, rows))
            root.inside = false
    }

    // The rows are made again with the entries: the row that had the focus (or the one now in
    // its place) takes it back.
    onEntriesChanged: {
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
    visible: Queue.waiting > 0 || (Queue.on && (Queue.position > 0 || root.held || root.entries.length > 0))


    // Why the queue waits, in amber, and the two ways on.
    ColumnLayout {
        id: heldBlock
        objectName: "queueHeld"
        visible: root.held
        spacing: Theme.space2
        Layout.fillWidth: true
        Layout.minimumWidth: 0

        AppLabel {
            id: heldText
            objectName: "queueHeldText"
            text: root.held ? ExperimentWords.heldText(Queue.held, root.parameters) : ""
            color: root.held && ExperimentWords.heldTone(Queue.held.code) === "danger" ? Theme.danger : Theme.warning
            wrap: true
            Layout.fillWidth: true
            Layout.minimumWidth: 0
        }
        // What a changed summary differs by, line by line (only for `confirm-changed`).
        Repeater {
            id: heldLines
            model: root.held ? ExperimentWords.changedLines(Queue.held) : []

            AppLabel {
                required property string modelData
                id: heldLine
                objectName: "queueHeldLine"
                text: modelData
                textFormat: Text.PlainText // plugin's words, not markup
                role: "detail"
                color: Theme.textSecondary
                wrap: true
                Layout.fillWidth: true
                Layout.minimumWidth: 0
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
                objectName: "clearQueueButton"
                text: qsTr("Clear the queue")
                onClicked: root.askClear()
            }
        }
    }

    AppScroller {
        id: scroller
        objectName: "queueList"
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
            Keys.onUpPressed: event => event.accepted = root.step(-1)
            Keys.onDownPressed: event => event.accepted = root.step(1)

            Repeater {
                id: repeater
                model: root.entries
                // A run is a row, a hold point a divider; the focus things are the same for both.
                delegate: Loader {
                    id: slot
                    required property var modelData
                    required property int index
                    // the row or hold point this slot holds
            readonly property Item row: slot.item as Item
            readonly property bool hold: slot.modelData.kind === "hold"
                    sourceComponent: slot.hold ? holdPoint : runRow
                    Layout.fillWidth: true
                    Layout.minimumWidth: 0
            
                    Component {
                        id: runRow
                        AppQueueRow {
                            id: row
                            objectName: "queueRow"
                            onMoveRequested: by => Queue.move(slot.modelData.id, by)
                            onRemoveRequested: Queue.remove(slot.modelData.id)
                            onEditRequested: Queue.edit(slot.modelData.id)
                            onHoldRequested: row.holdAbove ? Queue.removeHold(slot.modelData.id) : Queue.addHold(slot.modelData.id)
                            position: root.placeOf(slot.index)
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
                            objectName: "queueHold"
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
        visible: !Queue.on && !Run.busy && Queue.waiting > 0
        text: qsTr("Run the queue")
        variant: "accent"
        keys: [KeyLabels.enter]
        Layout.alignment: Qt.AlignLeft
        onClicked: Queue.run()
    }

    AppConfirmDialog {
        id: clearDialog
        objectName: "clearQueueDialog"
        spacing: Theme.space3
    title: qsTr("Clear the queue?")
        message: qsTr("%n run(s) waiting will be dropped.", "", Queue.waiting)
        confirmText: qsTr("Clear the queue")
        cancelText: qsTr("Keep it")
        danger: true
        onConfirmed: Queue.clear()
    }
}
