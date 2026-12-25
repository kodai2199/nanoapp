pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import NanoApp.Theme

// A grid of cards, as many columns as fit (never narrower than the card minimum). One Tab stop; the
// arrows move in two dimensions. The cards come from `delegate` (an AppSelectCard), the last cell from
// `trailing` (an AppDashedCard). The current card is selected and ringed by the grid.
Control {
    id: root
    // The repeater, for a test to reach card i; and the trailing card, once loaded.
    readonly property Item cards: repeater
    readonly property QtObject tile: trailingLoader.item

    property var model: []
    property Component delegate
    property Component trailing
    property Component emptyItem
    property int currentIndex: 0
    // The narrowest a card may be; the grid has as many columns as fit.
    property int minCardWidth: Theme.cardMinWidth
    // Optional: the role of an entry of `model` (an array) that tells cards apart. With it the selection follows
    // a card when an earlier one is removed; without it the selection keeps its index.
    property string keyRole
    property string label
    // True: one click on a card opens it, as Enter does (cards that are ways in); false: a click selects and a
    // double click opens.
    property bool clickOpens: false
    // Room round the cards for the selection and focus rings, which are drawn outside them.
    readonly property int margin: Theme.selectionRingWidth + Theme.focusWidth
    readonly property int columns: Math.min(Theme.gridMaxColumns, Math.max(1, Math.floor((width - margin * 2 + Theme.gridGap)
        / (root.minCardWidth + Theme.gridGap))))
    readonly property real cellWidth: (width - margin * 2 - (columns - 1) * Theme.gridGap) / columns
    readonly property int modelCount: repeater.count
    // What the cards need, margins included: a caller that sizes the grid to its cards reads this.
    readonly property real contentHeight: grid.height + margin * 2
    readonly property int count: modelCount + (trailing ? 1 : 0)
    // The last card takes a whole row: the trailing cell does too, and the caller may make it short.
    readonly property bool trailingWide: layoutRevision >= 0 && modelCount > 0 && isWide(repeater.itemAt(modelCount - 1))
    signal activated(int index)
    signal removeRequested(int index)
    signal menuRequested(int index, point where)
    signal leftEdge
    // Down from the last row.
    signal downEdge
    // Bumped when cards come or go, so bindings that read `indexOfCard` look again.
    property int layoutRevision: 0
    property int knownCount: 0
    property var knownKeys: []

    // A card that takes a whole row (it says `fullWidth`).
    function isWide(card: var): bool {
        return card?.fullWidth === true
    }

    function cardAt(index: int): Item {
        return index < modelCount ? repeater.itemAt(index) : trailingLoader.item as Item
    }

    function cellAt(index: int): Item {
        return index < modelCount ? repeater.itemAt(index) : trailingLoader
    }

    // The place of each card, worked out once for each `layoutRevision`: a loop in every card's bindings
    // is quadratic, and with a hundred cards each change of the model cost ten thousand steps.
    readonly property var cardPlaces: {
        const places = new Map()
        if (root.layoutRevision >= 0) {
            for (let i = 0; i < root.modelCount; i++)
                places.set(repeater.itemAt(i), i)
        }
        return places
    }

    function indexOfCard(card: Item): int {
        if (!card)
            return -1
        const place = root.cardPlaces.get(card)
        if (place !== undefined)
            return place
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
        // A card that sets `fullWidth` takes a whole row of its own, the others one cell.
    const wide = () => card.fullWidth === true
    card.Layout.fillWidth = true
    card.Layout.minimumWidth = 0
    card.Layout.alignment = Qt.AlignTop | Qt.AlignLeft
    card.Layout.preferredWidth = Qt.binding(() => wide() ? root.width - root.margin * 2 : root.cellWidth)
    card.Layout.columnSpan = Qt.binding(() => wide() ? root.columns : 1)
        if (card.selected !== undefined)
            card.selected = Qt.binding(() => root.layoutRevision >= 0 && root.currentIndex === root.indexOfCard(card))
        if (card.focusShown !== undefined)
            card.focusShown = Qt.binding(() => root.visualFocus && root.layoutRevision >= 0
                                         && root.currentIndex === root.indexOfCard(card))
        if (card.focusPolicy !== undefined)
            card.focusPolicy = Qt.NoFocus
        if (card.clicked)
            card.clicked.connect(() => {
                root.pick(card)
                if (root.clickOpens)
                    root.activated(root.indexOfCard(card))
            })
        // Opening by click already: the second click of a double click must not open twice.
        if (card.activated && !root.clickOpens)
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

    // The cell `other` is on the same row as `index` (cards may span a row, so rows come from where they are).
    function sameRow(index: int, other: int): bool {
        if (index < 0 || other < 0 || other >= count)
            return false
        const a = cellAt(index)
        const b = cellAt(other)
        return !!a && !!b && Math.abs(a.y - b.y) < 1
    }

    // The cell nearest across, in the next row up (-1) or down (1); `none` when there is no such row.
    function beside(index: int, step: int, none: int): int {
        const from = cellAt(index)
        if (!from)
            return none
        let rowY = null
        for (let i = 0; i < count; i++) {
            const cell = cellAt(i)
            const gap = cell ? (cell.y - from.y) * step : 0
            if (gap >= 1 && (rowY === null || (cell.y - rowY) * step < 0))
                rowY = cell.y
        }
        if (rowY === null)
            return none
        const centre = from.x + from.width / 2
        let best = none
        let away = Infinity
        for (let i = 0; i < count; i++) {
            const cell = cellAt(i)
            if (!cell || Math.abs(cell.y - rowY) >= 1)
                continue
            const far = Math.abs(cell.x + cell.width / 2 - centre)
            if (far < away - 0.5) {
                away = far
                best = i
            }
        }
        return best
    }

    function menuForCurrent(): void {
        const card = cardAt(currentIndex)
        if (card && currentIndex < modelCount)
            menuRequested(currentIndex, Qt.point(card.width / 2, card.height))
    }

    function keysOf(): var {
        // a list from Python is list-like, not always a JS array
        if (keyRole === "" || model === null || typeof model !== "object" || typeof model.length !== "number")
            return []
        return Array.from(model, entry => entry ? entry[keyRole] : undefined)
    }
    // The model changed: keep the selection valid. The trailing cell stays current if it was; else the card
    // follows its key, or keeps its index (so the card that takes the place of a removed one is selected), and
    // the index never leaves the cells.
    function reconcile(): void {
        const was = currentIndex
        const wasCount = knownCount
        const wasKeys = knownKeys
        const n = repeater.count
        const cells = n + (trailing ? 1 : 0)
        knownCount = n
        knownKeys = keysOf()
        let to = was
        if (trailing && wasCount > 0 && was === wasCount) {
            to = n
        } else if (was < wasKeys.length) {
            const at = knownKeys.indexOf(wasKeys[was])
            if (at >= 0)
                to = at
        }
        layoutRevision++
        currentIndex = Math.max(0, Math.min(to, cells - 1))
        Qt.callLater(ensureVisible)
    }
    onCurrentIndexChanged: ensureVisible()
    onColumnsChanged: Qt.callLater(ensureVisible)
    padding: 0
    focusPolicy: Qt.StrongFocus
    Accessible.role: Accessible.List
    Accessible.name: label

    Keys.onPressed: event => {
        // A field in a card keeps its keys; Alt+Left and its like belong to the window.
        if (!root.activeFocus || event.modifiers & (Qt.AltModifier | Qt.MetaModifier)) {
            event.accepted = false
            return
        }
        // the arrows go by where the cards are: cards made a moment ago are placed first
        grid.ensurePolished()
        const n = count
            const here = currentIndex
        let to = here
        event.accepted = n > 0
        switch (event.key) {
        case Qt.Key_Left:
            if (sameRow(here, here - 1))
                to = here - 1
            else
                leftEdge()
            break
        case Qt.Key_Right:
            if (sameRow(here, here + 1))
                to = here + 1
            break
        case Qt.Key_Up:
            to = beside(here, -1, here)
            break
        case Qt.Key_Down:
            to = beside(here, 1, -1)
            if (to < 0) {
                to = here
                downEdge()
            }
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
        contentHeight: root.contentHeight
        boundsBehavior: Flickable.StopAtBounds
        ScrollBar.vertical: AppScrollBar {}

        GridLayout {
            id: grid

            x: root.margin
            y: root.margin
            width: root.width - root.margin * 2
            columns: root.columns
            columnSpacing: Theme.gridGap
            rowSpacing: Theme.gridGap
            uniformCellWidths: true

            Repeater {
                id: repeater

                model: root.model
                delegate: root.delegate
                onItemAdded: (index, item) => root.wire(item)
                onCountChanged: root.reconcile()
                onModelChanged: root.reconcile()
            }
            Loader {
                id: trailingLoader

                visible: root.trailing !== null
                sourceComponent: root.trailing
                Layout.fillWidth: true
                Layout.preferredWidth: root.trailingWide ? root.width - root.margin * 2 : root.cellWidth
                Layout.columnSpan: root.trailingWide ? root.columns : 1
                Layout.alignment: Qt.AlignTop | Qt.AlignLeft
                Layout.preferredHeight: (item as Item)?.implicitHeight ?? 0
                onLoaded: root.wire(item)
            }
        }
    }

    Loader {
        anchors.fill: parent
        active: root.modelCount === 0
        sourceComponent: root.emptyItem
    }
}
