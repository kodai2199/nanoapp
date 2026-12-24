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
        function onRefusedProblem(action, problem) { root.win.fail(problem, "shell") }  // lint-ok: the name of a bridge, not shown
    }
    Connections {
        target: ExperimentConnections
        function onRefusedProblem(action, problem) { root.win.fail(problem, "connections") } // lint-ok: name of a bridge, not shown
    }

    Connections {
        target: Users
        function onUsersChanged() { Qt.callLater(root.win.settle) }
        function onRefusedProblem(action, problem) { root.win.fail(problem, "users") }  // lint-ok: the name of a bridge, not shown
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
        function onRefusedProblem(action, problem) { root.win.fail(problem, "projects") }  // lint-ok: the name of a bridge, not shown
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
        target: Instruments
        function onActiveChanged() {
            root.win.commands.register()
            // The simulated switch in Settings reopens the instruments: the sheet keeps the focus.
            if (!root.win.overlays.settings.opened)
                root.win.changed()
        }
        function onInstrumentsChanged() { Qt.callLater(root.win.settle) }
        function onDriversChanged() { Qt.callLater(root.win.settle) }
        // A refusal of the switch in Settings shows on the sheet; the others on the instruments screen.
        function onRefusedProblem(action, problem) {
            if ((action === "setShowSimulated" || action === "reload") && root.win.overlays.settings.opened) // lint-ok: names of slots, not shown
            {
                root.win.overlays.settings.message = Messages.said(problem)
                root.win.overlays.settings.queueMessage = problem.code === "runs-waiting" ? Messages.said(problem) : ""  // lint-ok: a code, not shown
            }
            // the instruments are left already, or the switch was not pressed on them: the message is for the screen that follows
            else if (action === "leave" || action === "setShowSimulated" && (Shell.section !== "instruments" || problem.code === "os-error")) {  // lint-ok: codes and names, not shown
                root.win.message = Messages.said(problem)
                if (root.win.inProject)
                    root.win.instrumentsMessage = root.win.message
            }
        }
    }
    Connections {
        target: Settings
        function onRefusedProblem(action, problem) { root.win.fail(problem, "settings") }  // lint-ok: the name of a bridge, not shown
    }
    Connections {
        target: Finder
        function onRefusedProblem(action, problem) { root.win.fail(problem, "finder") }  // lint-ok: the name of a bridge, not shown
    }
    Connections {
        target: Language
        function onRefusedProblem(action, problem) { root.win.fail(problem, "language") }  // lint-ok: the name of a bridge, not shown
        function onLanguageChanged() { root.win.commands.register() }
        function onLanguagesChanged() { root.win.commands.register() }
    }

    Connections {
        target: Navigator
        function onRefusedProblem(action, problem) { root.win.fail(problem, "navigator") }  // lint-ok: the name of a bridge, not shown
    }
}
