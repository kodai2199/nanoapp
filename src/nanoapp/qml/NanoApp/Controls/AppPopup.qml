import QtQuick
import QtQuick.Controls.Basic
import NanoApp.Theme

// What the app's pop-ups share: they sit over the whole window, take the focus and are drawn on the overlay
// surface with its shadow; a modal one that dims puts the scrim behind it.
Popup {
    id: root

    // The corner radius of the surface; 0 for a sheet that fills a side of the window.
    property real surfaceRadius: Theme.radiusLarge
    // The keyboard opened the pop-up, or the last thing used in it was a key (not a click).
    property bool keyboard: false
    // The item that had the focus when the pop-up opened.
    property Item previousFocus

    // The item is a control that shows its keyboard ring (not every focus item has `visualFocus`).
    function hasRing(item: var): bool {
        return item?.visualFocus === true
    }
    // For a pop-up with no fade out: `saveFocus` as it is about to show, `giveFocusBack` once closed. One
    // that fades uses `FocusReturn`, which knows of the pop-ups opened meanwhile.
    function saveFocus(): void {
        previousFocus = root.parent ? root.parent.Window.activeFocusItem : null
        keyboard = hasRing(previousFocus)
    }
    // The ring comes back if the keyboard opened the pop-up or was the last thing used.
    function giveFocusBack(): void {
        if (previousFocus) {
            // Qt may have given the focus back already, with its own reason: take it and give it again.
            previousFocus.focus = false
            previousFocus.forceActiveFocus(root.keyboard ? Qt.TabFocusReason : Qt.MouseFocusReason)
        }
        previousFocus = null
    }

    parent: Overlay.overlay
    focus: true

    Overlay.modal: Rectangle {
        color: Theme.scrim
    }

    background: Rectangle {
        radius: root.surfaceRadius
        color: Theme.surfaceOverlay
        border.width: Theme.borderWidth
        border.color: Theme.dividerStrong

        AppShadow {
            radius: parent.radius
        }
    }
}
