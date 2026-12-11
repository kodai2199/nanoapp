pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import NanoApp.Theme

// A floating menu. `items`: `{id, text, iconName, keys, danger, separator, note, off, reason, checked}` (a `checked`
// entry, true or false, is a checkable one: a tick shows while it is true; an `off` entry is muted, skipped
// by the keys and does nothing; its `reason` is said under it). Up, Down, Home, End,
// Enter and Esc work; a letter jumps to the next item starting with it; a click outside closes it; focus
// goes back to where it was.
Popup {
    id: root

    property var items: []
    property int currentIndex: -1
    property Item previousFocus
    signal triggered(string itemId)

    // The item is a control that shows its keyboard ring (not every focus item has `visualFocus`).
    function hasRing(item: var): bool {
        return item?.visualFocus === true
    }
    function isAction(entry): bool {
        return entry !== undefined && !entry.separator && !entry.note && entry.off !== true
    }

    function step(from: int, direction: int): int {
        for (let i = from + direction; i >= 0 && i < items.length; i += direction) {
            if (isAction(items[i]))
                return i
        }
        return from
    }

    function first(): int {
        return isAction(items[0]) ? 0 : step(0, 1)
    }

    function last(): int {
        return isAction(items[items.length - 1]) ? items.length - 1 : step(items.length - 1, -1)
    }

    function choose(index: int): void {
        if (!isAction(items[index]))
            return
        const picked = items[index].id
        close()
        triggered(picked)
    }

    // A row of the menu; `rowWidth` is what it wants of the menu's width (set by its delegate).
    component MenuRow: ColumnLayout {
        property real rowWidth: 0
    }

    // The width the widest action's row wants (a long label gives way to nothing: the menu grows).
    property real wide: 0
    function measure(): void {
        let widest = 0
        for (let i = 0; i < rows.count; i++)
            widest = Math.max(widest, (rows.itemAt(i) as MenuRow)?.rowWidth ?? 0)
        wide = widest + leftPadding + rightPadding
    }

    // Opens the menu with its top left corner at `where` in `anchor`'s coordinates, kept inside the window.
    function openAt(anchor: Item, where: point): void {
        measure()
        const area = Overlay.overlay
        const spot = anchor.mapToItem(area, where.x, where.y)
        x = Math.max(Theme.space2, Math.min(spot.x, area.width - width - Theme.space2))
        wantedY = spot.y
        place()
        open()
    }

    // Where the menu's top is: where it was asked, moved up while it would run past the window's bottom. Said again whenever
    // the menu's height changes: a long note wraps only once the width is set, after the menu was placed.
    property real wantedY: 0
    function place(): void {
        const area = Overlay.overlay
        y = Math.max(Theme.space2, Math.min(wantedY, area.height - height - Theme.space2))
    }
    onHeightChanged: if (visible) place()

    parent: Overlay.overlay
    modal: true
    dim: false
    focus: true
    closePolicy: Popup.CloseOnEscape | Popup.CloseOnPressOutside
    padding: Theme.space2 - Theme.space1 / 2
    width: Math.min(Math.max(Theme.menuWidth, wide), parent ? parent.width - Theme.space4 : Theme.menuWidth)
    implicitHeight: contentHeight + topPadding + bottomPadding
    // never taller than the window: past that the rows scroll
    height: Math.min(implicitHeight, parent ? parent.height - Theme.space4 : implicitHeight)

    onAboutToShow: {
        measure()
        previousFocus = root.parent ? root.parent.Window.activeFocusItem : null
        keyboard = hasRing(previousFocus)
        currentIndex = first()
    }
    onOpened: list.forceActiveFocus(Qt.PopupFocusReason)
    // A popup that closed a moment ago gives its focus back late (when its fade ends): that must not
    // take the focus from a menu that opened meanwhile, the keys would miss the menu.
    Connections {
        target: root.parent ? root.parent.Window.window : null
        function onActiveFocusItemChanged() {
            if (root.opened)
                Qt.callLater(root.keepFocus)
        }
    }
    function keepFocus(): void {
        if (root.opened && !list.activeFocus)
            list.forceActiveFocus(Qt.PopupFocusReason)
    }
    onClosed: {
        if (previousFocus)
            // The ring comes back if the keyboard opened the menu or was the last thing used.
            // Qt may have given the focus back already, with its own reason: take it and give it again.
            previousFocus.focus = false
            previousFocus.forceActiveFocus(root.keyboard ? Qt.TabFocusReason : Qt.MouseFocusReason)
        previousFocus = null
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

    // The rows scroll when the menu is taller than the window; the current row is kept in view.
    function reveal(): void {
        const row = rows.itemAt(currentIndex)
        if (!row)
            return
        if (row.y < scroller.contentY)
            scroller.contentY = row.y
        else if (row.y + row.height > scroller.contentY + scroller.height)
            scroller.contentY = Math.min(row.y, row.y + row.height - scroller.height)
    }
    onCurrentIndexChanged: reveal()

    contentItem: Flickable {
        id: scroller

        clip: true
        implicitHeight: list.implicitHeight
        contentWidth: width
        contentHeight: list.implicitHeight
        boundsBehavior: Flickable.StopAtBounds
        ScrollBar.vertical: AppScrollBar {}

        ColumnLayout {
            id: list

            width: scroller.width
            spacing: 0
            Accessible.role: Accessible.PopupMenu
            Accessible.name: root.items.length > 0 ? root.items[0].text ?? "" : ""

            Keys.onPressed: event => {
                root.keyboard = true
                event.accepted = true
                switch (event.key) {
                case Qt.Key_Down:
                    root.currentIndex = root.step(root.currentIndex, 1)
                    break
                case Qt.Key_Up:
                    root.currentIndex = root.step(root.currentIndex, -1)
                    break
                case Qt.Key_Home:
                    root.currentIndex = root.first()
                    break
                case Qt.Key_End:
                    root.currentIndex = root.last()
                    break
                case Qt.Key_Return:
                case Qt.Key_Enter:
                case Qt.Key_Space:
                    root.choose(root.currentIndex)
                    break
                default:
                    event.accepted = false
                    if (event.text.length === 1 && !(event.modifiers & (Qt.ControlModifier | Qt.AltModifier))) {
                        const letter = event.text.toLowerCase()
                        const count = root.items.length
                        for (let k = 1; k <= count; k++) {
                            const i = (root.currentIndex + k) % count
                            const entry = root.items[i]
                            if (root.isAction(entry) && entry.text.toLowerCase().startsWith(letter)) {
                                root.currentIndex = i
                                event.accepted = true
                                break
                            }
                        }
                    }
                }
            }

            Repeater {
                id: rows
                model: root.items

                MenuRow {
                    id: entry

                    required property int index
                    required property var modelData
                    readonly property bool action: root.isAction(modelData)
                    readonly property bool current: action && root.currentIndex === index
                    readonly property bool danger: modelData.danger === true
                    readonly property bool off: modelData.off === true
                    // What the action's row wants of the menu's width, its margins counted.
                    rowWidth: action || off ? rowContent.implicitWidth + (Theme.space3 - Theme.space1 / 2) * 2 : 0
                    readonly property bool checkable: modelData.checked !== undefined
                    readonly property string icon: modelData.iconName ?? ""

                    spacing: 0
                    Layout.fillWidth: true
                    Accessible.role: action ? Accessible.MenuItem : Accessible.StaticText
                    Accessible.checkable: checkable
                    Accessible.checked: modelData.checked === true
                    Accessible.name: modelData.text ?? ""

                    Item {
                        visible: entry.modelData.separator === true
                        Layout.fillWidth: true
                        Layout.preferredHeight: Theme.space3 + Theme.borderWidth

                        Rectangle {
                            x: Theme.space1
                            width: parent.width - Theme.space1 * 2
                            anchors.verticalCenter: parent.verticalCenter
                            height: Theme.borderWidth
                            color: Theme.divider
                        }
                    }
                    AppLabel {
                        visible: entry.modelData.note === true
                        text: entry.modelData.text ?? ""
                        role: "detail"
                        wrap: true
                        Layout.fillWidth: true
                        Layout.leftMargin: Theme.space3 - Theme.space1 / 2
                        Layout.rightMargin: Theme.space3 - Theme.space1 / 2
                        Layout.topMargin: Theme.space1
                        Layout.bottomMargin: Theme.space1
                    }
                    Rectangle {
                        visible: entry.action || entry.off
                        radius: Theme.radiusMedium
                        color: entry.current ? (entry.danger ? Theme.dangerSurface : Theme.accentSoft) : Theme.clear
                        Layout.fillWidth: true
                        Layout.preferredHeight: Theme.menuItemHeight

                        RowLayout {
                            id: rowContent
                            anchors.fill: parent
                            anchors.leftMargin: Theme.space3 - Theme.space1 / 2
                            anchors.rightMargin: Theme.space3 - Theme.space1 / 2
                            spacing: Theme.space3 - Theme.borderWidth * 2

                            Icon {
                                visible: entry.icon !== "" || entry.checkable
                                opacity: entry.checkable && entry.modelData.checked !== true ? 0 : 1
                                name: entry.checkable ? "check" : entry.icon
                                size: Theme.iconSmall
                                color: entry.off ? Theme.textDisabled : entry.danger ? Theme.danger : Theme.textMuted
                                Layout.alignment: Qt.AlignVCenter
                            }
                            AppLabel {
                                text: entry.modelData.text ?? ""
                                font.weight: Theme.weightMedium
                                color: entry.off ? Theme.textDisabled : entry.danger ? Theme.danger : Theme.text
                                Layout.fillWidth: true
                                Layout.alignment: Qt.AlignVCenter
                            }
                            AppKeys {
                                visible: !entry.off && (entry.modelData.keys ?? []).length > 0
                                keys: entry.modelData.keys ?? []
                                Layout.alignment: Qt.AlignVCenter
                            }
                        }
                        FocusRing {
                            visible: entry.current && root.keyboard
                            outside: false
                            controlRadius: Theme.radiusMedium
                        }
                        MouseArea {
                            anchors.fill: parent
                            enabled: !entry.off
                            hoverEnabled: true
                            onPositionChanged: {
                                root.keyboard = false
                                root.currentIndex = entry.index
                            }
                            onClicked: root.choose(entry.index)
                        }
                    }
                    AppLabel {
                        visible: entry.off && (entry.modelData.reason ?? "") !== ""
                        text: entry.modelData.reason ?? ""
                        role: "detail"
                        wrap: true
                        Layout.fillWidth: true
                        Layout.leftMargin: Theme.space3 - Theme.space1 / 2
                        Layout.rightMargin: Theme.space3 - Theme.space1 / 2
                        Layout.bottomMargin: Theme.space1
                    }
                }
            }
        }
    }

    // True once a key was used: the current item then shows the ring.
    property bool keyboard: false
}
