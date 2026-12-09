pragma ComponentBehavior: Bound
import QtQuick
import NanoApp.Controls
import NanoApp.Bridge

// The keys of the whole window, and the hints the status line shows for them outside a project.
// The mouse's back button arrives as Esc (the window's filter in nanoapp/app.py). The window's frame
// passes on the keys a field, a list or a sheet did not take; Ctrl+1 .. Ctrl+3 work from anywhere
// in a project, a text field included (which would type the digit when it is plain), once per press.
// Where a key means more than one thing, the first action that is on wins.
AppActions {
    id: root
    objectName: "windowActions"

    required property var win

    enabled: !root.win.overlayOpen
    readonly property var shell: root.win.shell
    readonly property var start: root.shell.start

    actions: [
        { id: "finder", key: "Ctrl+F", label: qsTr("find"), run: () => Navigator.open("finder", { query: "" }) },
        { id: "settings", key: "Ctrl+,", label: qsTr("settings"), run: () => Navigator.open("settings", {}) },
        { id: "help", key: "F1", silent: true, run: () => Navigator.open("help", {}) },
        { id: "rename", key: "F2", silent: true, enabled: !root.win.inProject && root.start.grid.activeFocus, run: () => root.win.overlays.askRenameProject(root.start.current) },
        { id: "stop", key: "Ctrl+.", silent: true, enabled: root.shell.runBar.visible, run: () => Run.stop() },
        { id: "add-instrument", key: "Ctrl+I", silent: true, enabled: root.win.inProject, run: () => root.shell.bench.openAdd() },
        { id: "new-project", key: "Ctrl+N", label: qsTr("new project"), enabled: !root.win.inProject, run: () => root.win.askNewProject() },
        { id: "new-user", key: "Ctrl+U", label: qsTr("new user"), enabled: !root.win.inProject, run: () => root.win.askNewUser() },
        { id: "find-projects", key: "F3", label: qsTr("find"), enabled: !root.win.inProject && root.start.findField.visible, run: () => root.start.focusFind() },
        { id: "find-runs", key: "F3", silent: true, enabled: root.win.inProject && Shell.section === "runs" && !root.shell.runsScreen.opened, run: () => root.shell.runsScreen.focusFind() }, // lint-ok: a section code, not shown
        { id: "find-experiments", key: "F3", silent: true, enabled: root.win.inProject && Shell.section === "experiments" && !root.win.showsExperimentPage, run: () => root.shell.experiments.focusFind() }, // lint-ok: a section code, not shown
        { id: "clear-filter", key: "Esc", label: qsTr("clear the filter"), enabled: !root.win.inProject && root.start.query !== "", run: () => { root.start.clearFilter(); root.start.focusMain() } },
        // Out of an empty find field first: back to the cards, as before.
        { id: "leave-find", key: "Esc", silent: true, enabled: !root.win.inProject && Shell.user !== "" && root.start.findField.field.activeFocus, run: () => root.start.focusMain() },
        { id: "switch-user", key: "Esc", label: qsTr("switch user"), enabled: !root.win.inProject && Shell.user !== "", run: () => root.win.switchUser() },
        { id: "back", key: "Esc", silent: true, enabled: root.win.inProject, run: () => root.win.back() },
        { id: "back-alt", key: "Alt+Left", silent: true, enabled: root.win.inProject, run: () => root.win.back() },
        { id: "section-1", key: "1", silent: true, enabled: root.win.inProject, run: () => root.win.chooseSection("bench") }, // lint-ok: codes, not shown
        { id: "section-2", key: "2", silent: true, enabled: root.win.inProject, run: () => root.win.chooseSection("experiments") }, // lint-ok: codes, not shown
        { id: "section-3", key: "3", silent: true, enabled: root.win.inProject, run: () => root.win.chooseSection("runs") }, // lint-ok: codes, not shown
        { id: "go-1", key: "Ctrl+1", silent: true, global: true, enabled: root.win.inProject, run: () => root.win.chooseSection("bench") }, // lint-ok: codes, not shown
        { id: "go-2", key: "Ctrl+2", silent: true, global: true, enabled: root.win.inProject, run: () => root.win.chooseSection("experiments") }, // lint-ok: codes, not shown
        { id: "go-3", key: "Ctrl+3", silent: true, global: true, enabled: root.win.inProject, run: () => root.win.chooseSection("runs") } // lint-ok: codes, not shown
    ]

    // What the status line says outside a project, by where the window is. The arrows, Enter and
    // Del are the cards' and users' own keys (`by`).
    set: root.win.selecting ? "select"
        : root.shell.nav.onUser ? "user"
        : root.win.blocked ? "blocked"
        : root.start.welcome ? "welcome"
        : root.start.noProjects ? "noProjects"
        : root.start.nothingFound ? "nothingFound"
        : "projects"
    sets: ({
        "select": [
            { keys: KeyLabels.arrows, label: qsTr("move"), by: "the users" },
            { keys: [KeyLabels.enter], label: qsTr("choose"), by: "the users" },
            "new-user",
            { keys: [KeyLabels.del], label: qsTr("move to trash"), by: "the users" }
        ],
        "user": [
            { keys: KeyLabels.vertical, label: qsTr("move"), by: "the side bar" },
            { keys: [KeyLabels.enter], label: qsTr("show projects"), by: "the side bar" },
            "new-user",
            { keys: [KeyLabels.del], label: qsTr("move to trash"), by: "the side bar" }
        ],
        "blocked": ["settings", "finder"],
        "welcome": ["new-user", "finder"],
        "noProjects": ["new-project", "new-user", "switch-user", "finder"],
        "nothingFound": ["clear-filter", "new-project"],
        "projects": [
            { keys: KeyLabels.arrows, label: qsTr("move"), by: "the projects" },
            { keys: [KeyLabels.enter], label: qsTr("open"), by: "the projects" },
            "new-project",
            "find-projects",
            { keys: [KeyLabels.del], label: qsTr("move to trash"), by: "the projects" },
            "switch-user"
        ]
    })
}
