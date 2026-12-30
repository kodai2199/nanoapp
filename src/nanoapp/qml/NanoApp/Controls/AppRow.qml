import QtQuick
import QtQuick.Controls.Basic
import NanoApp.Theme

// What a selectable row or card does: hover, keyboard focus, click, activation (Enter, double click) and the
// four ways of asking for its menu (the button, a right click, the Menu key, Shift+F10). The "more"
// button reserves no room: it is laid over the right end of a row (the top right corner of a card)
// while the pointer or the keyboard is on it.
Control {
    id: root

    property bool selected: false
    property bool hasMenu: false
    // The keys held (Qt.KeyboardModifier flags) at the last click, for a caller that selects by Ctrl and Shift.
    property int clickModifiers: 0
    // The accessible name of the "more" button; the title when empty.
    property string menuLabel
    // The title the accessible name is made of.
    property string accessibleTitle
    // True: the keyboard ring is drawn (the card grid, which holds the focus, sets it).
    property bool focusShown: visualFocus
    readonly property bool hot: hover.hovered
    // True while the mouse button is down on the row or card.
    readonly property bool down: area.pressed
    readonly property bool menuVisible: hasMenu && (hot || activeFocus || focusShown || moreAtTop && selected)
    // Where the "more" button sits: centred on the right edge, or at the top (a card).
    property bool moreAtTop: false
    property alias moreButton: more
    signal clicked
    signal activated
    signal menuRequested(point where)

    hoverEnabled: true
    focusPolicy: Qt.StrongFocus
    Accessible.role: Accessible.ListItem
    Accessible.name: accessibleTitle
    Accessible.focusable: true

    function askForMenu(): void {
        if (hasMenu)
            menuRequested(Qt.point(width / 2, height))
    }

    Keys.onReturnPressed: activated()
    Keys.onEnterPressed: activated()
    Keys.onSpacePressed: clicked()
    Keys.onMenuPressed: askForMenu()
    Keys.onPressed: event => {
        if (event.key === Qt.Key_F10 && (event.modifiers & Qt.ShiftModifier)) {
            askForMenu()
            event.accepted = true
        }
    }

    HoverHandler {
        id: hover
    }

    MouseArea {
        id: area

        anchors.fill: parent
        acceptedButtons: Qt.LeftButton | Qt.RightButton
        // the focus on the click, not the press: the row that loses it may fold a line away (the queue's
        // keys), and the rows under it would move from under the pointer before the release
        onClicked: mouse => {
            root.forceActiveFocus(Qt.MouseFocusReason)
            if (mouse.button === Qt.RightButton) {
                if (root.hasMenu)
                    root.menuRequested(Qt.point(mouse.x, mouse.y))
            } else {
                root.clickModifiers = mouse.modifiers
                root.clicked()
            }
        }
        onDoubleClicked: mouse => {
            if (mouse.button === Qt.LeftButton)
                root.activated()
        }
    }

    MoreButton {
        id: more

        objectName: "moreButton"
        parent: root
        visible: root.hasMenu
        opacity: root.menuVisible ? 1 : 0
        enabled: root.menuVisible
        z: 2
        x: root.width - width - Theme.space2
        y: root.moreAtTop ? Theme.space3 : (root.height - height) / 2
        label: root.menuLabel !== "" ? root.menuLabel : root.accessibleTitle
        onClicked: root.menuRequested(root.mapFromItem(more, Qt.point(0, more.height)))
    }
}
