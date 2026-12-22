import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import NanoApp.Theme

// A modal dialog in the middle of the window. What is declared inside goes between the title and the
// buttons; the buttons are given in `buttons`. What is inside scrolls when it is more than `bodyShare` of the
// window's height; the title and the buttons stay. Esc closes it; Tab stays inside; focus goes back to the
// item that had it.
Popup {
    id: root

    property string title
    default property alias content: contentColumn.data
    property alias buttons: buttonRow.data
    readonly property alias body: body
    // The width the buttons need in one row.
    readonly property real buttonsWidth: {
        let total = 0
        const items = buttonRow.children
        for (let i = 0; i < items.length; i++) {
            if (items[i].visible)
                total += items[i].implicitWidth + (total > 0 ? buttonRow.spacing : 0)
        }
        return total
    }
    // How much of the window's height what is inside may take before it scrolls.
    property real bodyShare: 0.6
    // The item that gets focus when the dialog opens; the first one in Tab order if empty.
    property Item initialFocus
    property Item previousFocus
    // The ring comes back to the opener if the keyboard opened the dialog or is how it is left.
    property bool keyboard: false

    parent: Overlay.overlay
    anchors.centerIn: parent
    modal: true
    focus: true
    closePolicy: Popup.CloseOnEscape
    padding: Theme.space5
    // Wide enough for its buttons, never wider than the window less a margin.
    implicitWidth: Math.min(Math.max(Theme.space7 * Theme.space2, buttonsWidth + padding * 2),
                            parent ? parent.width - Theme.space6 * 2 : 0)
    implicitHeight: contentHeight + topPadding + bottomPadding

    // Scrolls the body just far enough for `item` (inside the content) to show whole, so a line that
    // appears below the fold (an error) is not left unread.
    function reveal(item: var): void {
        const top = item.mapToItem(contentColumn, 0, 0).y
        const bottom = top + item.height
        if (bottom > body.contentY + body.height)
            body.contentY = Math.max(0, Math.min(body.contentHeight - body.height, bottom - body.height))
        else if (top < body.contentY)
            body.contentY = Math.max(0, top)
    }

    // The item is a control that shows its keyboard ring (not every focus item has `visualFocus`).
    function hasRing(item: var): bool {
        return item?.visualFocus === true
    }

    onAboutToShow: {
        previousFocus = root.parent ? root.parent.Window.activeFocusItem : null
        keyboard = hasRing(previousFocus)
        lastInside = null
        claimed = null
    }
    onAboutToHide: {
        const inside = root.parent ? root.parent.Window.activeFocusItem : null
        if (hasRing(inside))
            keyboard = true
    }
    onOpened: {
        const first = initialFocus ? initialFocus : contentItem.nextItemInFocusChain(true)
        if (first) {
            // The popup may have given the item its focus back already, with its own reason.
            first.focus = false
            first.forceActiveFocus(Qt.TabFocusReason)
        }
    }
    // A popup that closed a moment ago gives its focus back late (when its fade ends), and that can
    // land on an item behind this dialog while it is open, so that the keys miss it. The focus
    // then goes back to where it was in the dialog.
    property Item lastInside

    // An item of a popup opened while this one fades out (the queue's list, over the series
    // dialog): the focus stays its own when the fade ends.
    property Item claimed

    // the popup `item` is in, as its child of the overlay; null for an item on the page
    function popupOf(item: var): var {
        for (let p = item; p; p = p.parent) {
            if (p.parent === Overlay.overlay)
                return p
        }
        return null
    }
    function holds(item: var): bool {
        for (let p = item; p; p = p.parent) {
            if (p === root.contentItem)
                return true
        }
        return false
    }
    function inAPopup(item: var): bool {
        for (let p = item; p; p = p.parent) {
            if (p === Overlay.overlay)
                return true
        }
        return false
    }
    function keepFocus(): void {
        const item = root.parent ? root.parent.Window.activeFocusItem : null
        if (root.opened && root.lastInside && !holds(item) && !inAPopup(item))
            root.lastInside.forceActiveFocus(root.keyboard ? Qt.TabFocusReason : Qt.MouseFocusReason)
    }
    Connections {
        target: root.parent ? root.parent.Window.window : null
        function onActiveFocusItemChanged() {
            const item = root.parent.Window.activeFocusItem
            if (!root.opened) {
                const popup = root.popupOf(item)
                if (root.visible && popup && popup !== root.popupOf(root.contentItem)
                        && popup !== root.popupOf(root.previousFocus))
                    root.claimed = item
                return
            }
            if (root.holds(item))
                root.lastInside = item
            else if (!root.inAPopup(item))
                Qt.callLater(root.keepFocus)
        }
    }
    onClosed: {
        const back = root.previousFocus
        root.previousFocus = null
        if (root.claimed && root.popupOf(root.claimed)) {
            root.claimed.forceActiveFocus(Qt.TabFocusReason)
        } else if (back) {
            // Qt may have given the focus back already, with its own reason: take it and give it again.
            back.focus = false
            back.forceActiveFocus(root.keyboard ? Qt.TabFocusReason : Qt.MouseFocusReason)
        }
    }

    enter: Transition {
        NumberAnimation {
            property: "opacity"
            from: 0
            to: 1
            duration: Theme.durationNormal
        }
    }
    exit: Transition {
        NumberAnimation {
            property: "opacity"
            from: 1
            to: 0
            duration: Theme.durationFast
        }
    }

    Overlay.modal: Rectangle {
        color: Theme.scrim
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
        spacing: Theme.space4
        Accessible.role: Accessible.Dialog
        Accessible.name: root.title
        // A body longer than the dialog scrolls from the keyboard too: Page Up and Page Down reach what
        // no focusable item inside it would bring into view.
        Keys.onPressed: event => {
            const step = event.key === Qt.Key_PageDown ? body.height : event.key === Qt.Key_PageUp ? -body.height : 0
            if (step === 0 || body.contentHeight <= body.height)
                return
            body.contentY = Math.max(0, Math.min(body.contentHeight - body.height, body.contentY + step))
            event.accepted = true
        }

        AppLabel {
            text: root.title
            role: "number"
            wrap: true
            Layout.fillWidth: true
            Layout.minimumWidth: 0
        }
        AppScroller {
            id: body

            objectName: "dialogBody"
            // Clipped only while it scrolls: the focus rings of what is inside reach past its edge.
            clip: contentHeight > height
            contentHeight: contentColumn.implicitHeight
            Layout.fillWidth: true
            Layout.minimumWidth: 0
            Layout.minimumHeight: 0
            Layout.preferredHeight: Math.min(contentColumn.implicitHeight, root.parent ? root.parent.height * root.bodyShare : contentColumn.implicitHeight)

            ColumnLayout {
                id: contentColumn

                spacing: Theme.space3
                width: body.width
            }
        }
        // The buttons sit at the right; when they do not fit in one row they wrap onto the next.
        Flow {
            id: buttonRow

            spacing: Theme.space2
            Layout.alignment: Qt.AlignRight
            Layout.preferredWidth: Math.min(root.buttonsWidth, root.availableWidth)
            Layout.minimumWidth: 0
            // A button wider than the row (a wide font) is squeezed to it; its text elides.
            onChildrenChanged: {
                for (let i = 0; i < children.length; i++) {
                    const button = children[i]
                    button.width = Qt.binding(() => Math.min(button.implicitWidth, buttonRow.width))
                }
            }
        }
    }
}
