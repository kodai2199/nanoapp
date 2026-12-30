pragma Singleton
import QtQuick

QtObject {
    // Whether `item` is `ancestor` or sits under it.
    function holds(ancestor, item) {
        for (let found = item; found; found = found.parent) {
            if (found === ancestor)
                return true
        }
        return false
    }

    // Whether a mouse press gave `item` the focus. A view that scrolls to the focus leaves such an item
    // where the pointer is: scrolled from under it, the click is cancelled by the pointer's next move.
    function byMouse(item) {
        return item?.focusReason === Qt.MouseFocusReason
    }
}
