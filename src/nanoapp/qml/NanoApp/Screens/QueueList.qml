pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import NanoApp.Theme
import NanoApp.Controls
import NanoApp.Bridge

// The list of the runs queue, a drop-down under the chip of the title line: the waiting runs, each with its
// reorder, hold, series and remove, "Hold after this run" while a run goes, and "Add another run…". The chip and the
// side bar's line open it (`Navigator.open("queue")`); Esc or a click outside closes it. It is the queue card in a
// popup, so it keeps what the card does.
Popup {
    id: root
    objectName: "queueList"

    // The item it hangs from (the chip), none: the top right of the window.
    property Item anchorItem: null
    property Item previousFocus
    readonly property alias card: card
    readonly property alias holdAfter: holdAfter
    readonly property alias addButton: addButton
    readonly property alias seriesDialog: seriesDialog

    // "Add another run…" was chosen.
    signal addRequested

    function openFor(anchor: Item): void {
        root.anchorItem = anchor
        root.open()
    }

    function place(): void {
        const overlay = root.parent
        const margin = Theme.space4
        const corner = root.anchorItem ? root.anchorItem.mapToItem(overlay, root.anchorItem.width, root.anchorItem.height)
            : Qt.point(overlay.width - margin, Theme.contentPadding + Theme.space6)
        root.x = Math.round(Math.max(margin, Math.min(corner.x - root.width, overlay.width - root.width - margin)))
        root.y = Math.round(corner.y + Theme.space1)
    }

    parent: Overlay.overlay
    focus: true
    modal: false
    closePolicy: Popup.CloseOnEscape | Popup.CloseOnPressOutside
    padding: Theme.space4
    width: parent ? Math.min(Theme.finderWidth, parent.width - Theme.space4 * 2) : Theme.finderWidth
    height: parent ? Math.min(implicitHeight, parent.height - y - Theme.space4) : implicitHeight

    function focusFirst(): void {
        if (card.entries.length > 0)
            card.focusRow(0)
        else
            addButton.forceActiveFocus(Qt.TabFocusReason)
    }

    function keepFocus(): void {
        const now = root.parent.Window.activeFocusItem
        for (let item = now; item; item = item.parent) {
            if (item === root.contentItem)
                return
        }
        if (!root.opened)
            return
        const target = card.continueButton.visible ? card.continueButton : card.entries.length > 0 ? null : addButton
        if (target)
            target.forceActiveFocus(Qt.TabFocusReason)
        else
            card.focusRow(0)
    }

    onAboutToShow: {
        root.previousFocus = root.parent.Window.activeFocusItem
        root.place()
        // the rows are made with it: the first takes the focus once they are, before it is opened
        Qt.callLater(root.focusFirst)
    }
    onClosed: {
        const back = root.previousFocus
        root.previousFocus = null
        if (back && back.visible)
            back.forceActiveFocus(Qt.TabFocusReason)
    }

    // "Run the queue" hides when the run starts, and a held queue shows Continue: the focus is kept in the list, not
    // let go to the page.
    Connections {
        target: card.runQueueButton
        function onVisibleChanged() {
            if (!card.runQueueButton.visible && root.opened)
                Qt.callLater(root.keepFocus)
        }
    }
    Connections {
        target: card.continueButton
        function onVisibleChanged() {
            if (card.continueButton.visible && root.opened)
                Qt.callLater(root.keepFocus)
        }
    }

    // The last run went (and no run goes): nothing is left to list.
    Connections {
        target: QueueWords
        function onExistsChanged() {
            if (!QueueWords.exists && root.opened)
                root.close()
        }
    }

    background: Rectangle {
        radius: Theme.radiusLarge
        color: Theme.surfaceOverlay
        border.width: Theme.borderWidth
        border.color: Theme.dividerStrong

        AppShadow {
            radius: parent.radius
        }
    }
    contentItem: ColumnLayout {
        spacing: Theme.space3
        Accessible.role: Accessible.Pane
        Accessible.name: qsTr("Runs queue")

        QueueCard {
            id: card
            listed: true
            parameters: Run.experiment.parameters ?? []
            onSeriesRequested: ids => {
                seriesDialog.ids = ids
                seriesDialog.open()
            }
            onEmptied: addButton.forceActiveFocus(Qt.TabFocusReason)
        }
        AppSwitch {
            id: holdAfter
            objectName: "holdAfterSwitch"
            visible: Queue.on && Queue.waiting > 0 // with no run to hold there is no hold
            label: qsTr("Hold after this run")
            checked: Queue.holdAfter
            onToggled: Queue.setHoldAfter(checked)
        }
        AppButton {
            id: addButton
            objectName: "addAnotherRunButton"
            text: qsTr("Add another run…")
            iconName: "plus"
            Layout.alignment: Qt.AlignLeft
            onClicked: root.addRequested()
        }
    }

    SeriesDialog {
        id: seriesDialog
        onRepeated: (ids, parameter, text, waitBetween, settle) => Queue.repeatSeries(ids, parameter, text, waitBetween, settle)
    }
}
