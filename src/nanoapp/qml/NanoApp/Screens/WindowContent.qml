pragma ComponentBehavior: Bound
import QtQuick

// What the window holds once the bridges are registered: the frame with its screens, the sheets and
// dialogs, the commands, the keys and the reactions to the bridges. The window shows the logo until
// this is made (`Main`).
Item {
    id: root

    required property var win
    readonly property alias shell: shell
    readonly property var overlays: overlaysLoader.item
    readonly property alias commands: commands

    WindowShell {
        id: shell
        anchors.fill: parent
        win: root.win
        staged: root.win.staged
    }
    // The sheets and dialogs, after the window's first frame when staged.
    Loader {
        id: overlaysLoader
        active: root.overlaysOn
        sourceComponent: Overlays {
            win: root.win
        }
    }
    FinderCommands {
        id: commands
        win: root.win
    }
    // A property, not an `id`: see RunDetailsCard.
    readonly property WindowActions actions: WindowActions {
        win: root.win
    }
    Wiring {
        win: root.win
    }
    property bool overlaysOn: false
    // The sheets and the screens are made.
    readonly property bool built: root.overlays !== null && shell.built

    // After the window's first frame: the sheets, then one screen a turn.
    function buildAll() {
        root.overlaysOn = true
        while (shell.buildOne()) {}
    }
    function buildNext() {
        if (!root.overlaysOn)
            root.overlaysOn = true
        else if (!shell.buildOne())
            return
        Qt.callLater(root.buildNext)
    }
    Connections {
        target: root.win
        enabled: root.win.staged
        function onDrawnChanged() {
            if (root.win.drawn)
                Qt.callLater(root.buildNext)
        }
    }
    Component.onCompleted: {
        commands.register()
        root.win.changed()
        // Not staged: all at once, but not inside this item's own making (see `WindowShell`).
        if (!root.win.staged)
            Qt.callLater(root.buildAll)
    }
}
