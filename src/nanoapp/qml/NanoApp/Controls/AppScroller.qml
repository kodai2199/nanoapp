import QtQuick
import QtQuick.Controls.Basic
import NanoApp.Theme

// A column of content that scrolls, with the scroll bar of the lists. The width of the content is the width
// of the scroller; set `contentHeight`.
Flickable {
    id: root

    // Set where the content holds nothing to focus and must all be read: while it overflows the scroller
    // takes Tab (under this accessible name) and scrolls by the arrows, Page and Home/End.
    property string keyboardName: ""
    readonly property bool byKeyboard: keyboardName !== "" && contentHeight > height

    function scrollTo(y) {
        contentY = Math.max(0, Math.min(y, contentHeight - height))
    }

    clip: true
    contentWidth: width
    boundsBehavior: Flickable.StopAtBounds
    activeFocusOnTab: byKeyboard
    ScrollBar.vertical: AppScrollBar {
        policy: root.byKeyboard ? ScrollBar.AlwaysOn : ScrollBar.AsNeeded
    }
    Accessible.role: keyboardName !== "" ? Accessible.Pane : Accessible.NoRole
    Accessible.name: keyboardName

    Keys.onPressed: event => {
        if (!root.byKeyboard)
            return
        const step = Theme.space6
        const to = {
            [Qt.Key_Up]: contentY - step,
            [Qt.Key_Down]: contentY + step,
            [Qt.Key_PageUp]: contentY - height + step,
            [Qt.Key_PageDown]: contentY + height - step,
            [Qt.Key_Home]: 0,
            [Qt.Key_End]: contentHeight
        }[event.key]
        if (to !== undefined) {
            scrollTo(to)
            event.accepted = true
        }
    }

    // Over the view, not in what scrolls.
    FocusRing {
        objectName: "scrollerFocus"
        parent: root
        visible: root.activeFocus
        outside: false
        controlRadius: Theme.radiusSmall
    }
}
