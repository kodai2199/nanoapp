pragma ComponentBehavior: Bound
import QtQuick
import NanoApp.Bridge

// What the window does when a bridge says something: where a refusal shows, what to say in the
// status line, what to read again. No sheet here: they are `Overlays`'.
Item {
    id: root

    required property var win

    Connections {
        target: Shell
        function onDataFolderChanged() { Qt.callLater(root.win.ensureUser) }
        // A section set from the code (a test, a link): the focus follows it, as after a key.
        function onSectionChanged() { if (root.win.inProject) root.win.changed() }
        function onUserChanged() {
            root.win.commands.register()
            if (Shell.user === "") {
                Qt.callLater(root.win.ensureUser)
            } else {
                root.win.previousUser = Shell.user
                root.win.changed()
            }
        }
        function onRefused(action, code, detail) { root.win.fail(code, detail, "shell") }  // lint-ok: a code or a format, not shown
    }
    Connections {
        target: Users
        function onUsersChanged() { Qt.callLater(root.win.settle) }
        function onRefused(action, code, detail) { root.win.fail(code, detail, "users") }  // lint-ok: a code or a format, not shown
    }
    Connections {
        target: Projects
        function onProjectsChanged() { Qt.callLater(root.win.settle) }
        function onDone(action, detail) {
            if (action === "rename") {
                const names = detail.split("\t")
                root.win.say(qsTr("Renamed %1 to %2").arg(root.win.leaf(names[0])).arg(root.win.leaf(names[1])))
            }
        }
        function onRefused(action, code, detail) { root.win.fail(code, detail, "projects") }  // lint-ok: a code or a format, not shown
    }
    Connections {
        target: Runs
        // A refusal of these shows on the Runs screen, where they were asked.
        function onDone(action, detail) {
            if (action === "edit") {
                root.win.say(qsTr("Details saved"))
            } else if (action === "move") {
                const parts = detail.split("\t")
                root.win.say(qsTr("Moved %n run(s) to %1", "", parseInt(parts[0])).arg(parts[1]), parts[1])
            } else if (action === "trash") {
                root.win.say(qsTr("Moved %n run(s) to the trash", "", /^[0-9]+$/.test(detail) ? parseInt(detail) : 1))
            }
        }
    }
    Connections {
        target: Bench
        function onActiveChanged() {
            root.win.commands.register()
            // The simulated switch in Settings reopens the bench: the sheet keeps the focus.
            if (!root.win.overlays.settings.opened)
                root.win.changed()
        }
        function onInstrumentsChanged() { Qt.callLater(root.win.settle) }
        function onRolesChanged() { Qt.callLater(root.win.settle) }
        function onDriversChanged() { Qt.callLater(root.win.settle) }
        // A refusal of the switch in Settings shows on the sheet; the others on the bench screen.
        function onRefused(action, code, detail) {
            if (action === "setShowSimulated")
                root.win.overlays.settings.message = Messages.bench(code, detail)
            else if (action === "leave")  // the bench is left already: the message is for the screen that follows
                root.win.message = Messages.bench(code, detail)
        }
    }
    Connections {
        target: Settings
        function onRefused(action, code, detail) { root.win.fail(code, detail, "settings") }  // lint-ok: a code or a format, not shown
    }
    Connections {
        target: Finder
        function onRefused(action, code, detail) { root.win.fail(code, detail, "finder") }  // lint-ok: a code or a format, not shown
    }
    Connections {
        target: Language
        function onRefused(action, code, detail) { root.win.fail(code, detail, "language") }  // lint-ok: a code or a format, not shown
        function onLanguageChanged() { root.win.commands.register() }
        function onLanguagesChanged() { root.win.commands.register() }
    }

    Connections {
        target: Navigator
        function onRefused(action, code, detail) { root.win.fail(code, detail, "navigator") } // lint-ok: a code or a format, not shown
    }
}
