pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls.Basic
import NanoApp.Theme

// A grid of cards, as many columns as fit (never narrower than the card minimum). One Tab stop; the
// arrows move in two dimensions. The cards come from `delegate` (an AppSelectCard), the last cell from
// `trailing` (an AppDashedCard). The current card is selected and ringed by the grid.
Control {
    id: root

    property var model: []
    property Component delegate
    property Component trailing
    property Component emptyItem
    property int currentIndex: 0
    property string label
    // Room round the cards for the selection and focus rings, which are drawn outside them.
    readonly property int margin: Theme.selectionRingWidth + Theme.focusWidth
    readonly property int columns: Math.max(1, Math.floor((width - margin * 2 + Theme.gridGap)
                                                          / (Theme.cardMinWidth + Theme.gridGap)))
    readonly property real cellWidth: (width - margin * 2 - (columns - 1) * Theme.gridGap) / columns
    readonly property int modelCount: repeater.count
    readonly property int count: modelCount + (trailing ? 1 : 0)
    signal activated(int index)
    signal removeRequested(int index)
    signal menuRequested(int index, point where)
    signal leftEdge

    function cardAt(index: int): Item {
        return index < modelCount ? repeater.itemAt(index) : trailingLoader.item as Item
    }

    function cellAt(index: int): Item {
        return index < modelCount ? repeater.itemAt(index) : trailingLoader
    }

    function indexOfCard(card: Item): int {
        for (let i = 0; i < modelCount; i++) {
            if (repeater.itemAt(i) === card)
                return i
        }
        return trailingLoader.item === card ? modelCount : -1
    }

    function pick(card: Item): void {
        const index = indexOfCard(card)
        if (index >= 0)
            currentIndex = index
        forceActiveFocus(Qt.MouseFocusReason)
    }

    function wire(card: Item): void {
        if (!card)
            return
        card.width = Qt.binding(() => root.cellWidth)
        if (card.selected !== undefined)
            card.selected = Qt.binding(() => root.currentIndex === root.indexOfCard(card))
        if (card.focusShown !== undefined)
            card.focusShown = Qt.binding(() => root.visualFocus && root.currentIndex === root.indexOfCard(card))
        if (card.focusPolicy !== undefined)
            card.focusPolicy = Qt.NoFocus
        if (card.clicked)
            card.clicked.connect(() => root.pick(card))
        if (card.activated)
            card.activated.connect(() => root.activated(root.indexOfCard(card)))
        if (card.menuRequested)
            card.menuRequested.connect(where => root.menuRequested(root.indexOfCard(card), where))
    }

    function ensureVisible(): void {
        const cell = cellAt(currentIndex)
        if (!cell)
            return
        const top = cell.y
        const bottom = cell.y + cell.height + margin * 2
        const maxY = Math.max(0, flick.contentHeight - flick.height)
        if (top < flick.contentY)
            flick.contentY = Math.max(0, top)
        else if (bottom > flick.contentY + flick.height)
            flick.contentY = Math.min(maxY, bottom - flick.height)
    }

    function menuForCurrent(): void {
        const card = cardAt(currentIndex)
        if (card && currentIndex < modelCount)
            menuRequested(currentIndex, Qt.point(card.width / 2, card.height))
    }

    onCurrentIndexChanged: ensureVisible()
    padding: 0
    focusPolicy: Qt.StrongFocus
    Accessible.role: Accessible.List
    Accessible.name: label

    Keys.onPressed: event => {
        const n = count
        const columnCount = columns
        const here = currentIndex
        let to = here
        event.accepted = n > 0
        switch (event.key) {
        case Qt.Key_Left:
            if (here % columnCount === 0)
                leftEdge()
            else
                to = here - 1
            break
        case Qt.Key_Right:
            if (here % columnCount < columnCount - 1 && here < n - 1)
                to = here + 1
            break
        case Qt.Key_Up:
            if (here - columnCount >= 0)
                to = here - columnCount
            break
        case Qt.Key_Down:
            if (here + columnCount < n)
                to = here + columnCount
            else if (Math.floor((n - 1) / columnCount) > Math.floor(here / columnCount))
                to = n - 1
            break
        case Qt.Key_Home:
            to = 0
            break
        case Qt.Key_End:
            to = n - 1
            break
        case Qt.Key_Return:
        case Qt.Key_Enter:
        case Qt.Key_Space:
            activated(here)
            break
        case Qt.Key_Delete:
            if (here < modelCount)
                removeRequested(here)
            break
        case Qt.Key_Menu:
            menuForCurrent()
            break
        case Qt.Key_F10:
            if (event.modifiers & Qt.ShiftModifier)
                menuForCurrent()
            else
                event.accepted = false
            break
        default:
            event.accepted = false
        }
        if (to !== here)
            currentIndex = to
    }

    contentItem: Flickable {
        id: flick

        clip: true
        contentWidth: width
        contentHeight: grid.height + root.margin * 2
        boundsBehavior: Flickable.StopAtBounds
        ScrollBar.vertical: AppScrollBar {}

        Grid {
            id: grid

            x: root.margin
            y: root.margin
            columns: root.columns
            spacing: Theme.gridGap

            Repeater {
                id: repeater

                model: root.model
                delegate: root.delegate
                onItemAdded: (index, item) => root.wire(item)
            }
            Loader {
                id: trailingLoader

                visible: root.trailing !== null
                sourceComponent: root.trailing
                width: root.cellWidth
                height: (item as Item)?.implicitHeight ?? 0
                onLoaded: root.wire(item)
            }
        }
    }

    Loader {
        anchors.fill: parent
        active: root.count === 0
        sourceComponent: root.emptyItem
    }
}
