import QtQuick
import NanoApp.Controls

// A page of the window that Tab leaves by both ends: on to `nextItem` past its last control, back to
// `prevItem` from its first.
FocusScope {
    id: page

    property Item prevItem
    property Item nextItem
    readonly property var focused: Window.window ? Window.window.activeFocusItem : null

    Keys.onTabPressed: event => {
        const next = page.focused ? page.focused.nextItemInFocusChain(true) : null
        if (page.nextItem && next && !Tree.holds(page, next)) {
            page.nextItem.forceActiveFocus(Qt.TabFocusReason)
            event.accepted = true
        }
    }
    Keys.onBacktabPressed: event => {
        const before = page.focused ? page.focused.nextItemInFocusChain(false) : null
        if (page.prevItem && before && !Tree.holds(page, before)) {
            page.prevItem.forceActiveFocus(Qt.TabFocusReason)
            event.accepted = true
        }
    }
}
