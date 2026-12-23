import QtQuick
import QtQuick.Controls.Basic

// Where the focus goes when `popup` closes. The popup calls `save` in onAboutToShow, `closing` in
// onAboutToHide and `restore` in onClosed.
QtObject {
    id: root

    required property Popup popup
    // The item that had the focus when the popup opened.
    property Item previous
    // An item of a popup opened while this one fades out (the queue's list, over the series
    // dialog): the focus stays its own when the fade ends.
    property Item claimed

    function save(): void {
        const window = root.popup.parent ? root.popup.parent.Window.window : null
        const item = window ? window.activeFocusItem : null
        claimed = null
        previous = item
        // Opened while another one fades: what has the focus now goes with it (or is the bare window,
        // the window's root item: it had it meanwhile), so this one returns where that one does.
        for (const other of ClosingPopups.list) {
            if (other !== root && (item === root.popup.parent.parent || root.inside(item, other.popup.contentItem)))
                previous = other.previous
        }
        ClosingPopups.remove(root)
    }
    function closing(): void {
        ClosingPopups.add(root)
    }
    function restore(reason: int): void {
        ClosingPopups.remove(root)
        const back = root.previous
        root.previous = null
        if (root.claimed && root.popupOf(root.claimed)) {
            root.claimed.forceActiveFocus(Qt.TabFocusReason)
        } else if (back) {
            // Qt may have given the focus back already, with its own reason: take it and give it again.
            back.focus = false
            back.forceActiveFocus(reason)
        }
    }

    function inside(item: var, ancestor: var): bool {
        for (let p = item; p; p = p.parent) {
            if (p === ancestor)
                return true
        }
        return false
    }
    // the popup `item` is in, as its child of the overlay; null for an item on the page
    function popupOf(item: var): var {
        for (let p = item; p; p = p.parent) {
            if (p.parent === root.popup.parent)
                return p
        }
        return null
    }

    property Connections watch: Connections {
        target: root.popup.parent ? root.popup.parent.Window.window : null
        function onActiveFocusItemChanged() {
            if (root.popup.opened || !root.popup.visible)
                return
            const item = root.popup.parent.Window.activeFocusItem
            const other = root.popupOf(item)
            if (other && other !== root.popupOf(root.popup.contentItem) && other !== root.popupOf(root.previous))
                root.claimed = item
        }
    }
    Component.onDestruction: ClosingPopups.remove(root)
}
