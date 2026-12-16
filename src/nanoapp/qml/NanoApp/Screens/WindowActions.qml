pragma ComponentBehavior: Bound
import QtQuick
import NanoApp.Controls
import NanoApp.Bridge

// The keys of the whole window, and the hints the status line shows for them outside a project.
// The mouse's back button arrives as Esc, its forward button as the Forward key (the window's
// filter in nanoapp/app.py). The window's frame passes on the keys a field, a list or a sheet did not take;
// Ctrl+1 .. Ctrl+3 work from anywhere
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
        { id: "finder", key: "Ctrl+F", label: qsTr("find"), run: () => Navigator.open("finder", { query: "" }) }, // lint-ok: Ctrl+F, finder are codes and key names, not shown
        { id: "settings", key: "Ctrl+,", label: qsTr("settings"), run: () => Navigator.open("settings", {}) }, // lint-ok: Ctrl+,, settings are codes and key names, not shown
        { id: "help", key: "F1", silent: true, run: () => Navigator.open("help", {}) }, // lint-ok: a name or a code, not shown
        { id: "rename", key: "F2", silent: true, enabled: !root.win.inProject && root.start.grid.activeFocus, run: () => root.win.overlays.askRenameProject(root.start.current) }, // lint-ok: a name or a code, not shown
        { id: "stop", key: "Ctrl+.", silent: true, enabled: root.shell.runBar.visible, run: () => Run.stop() }, // lint-ok: a name or a code, not shown
        { id: "add-instrument", key: "Ctrl+I", silent: true, enabled: root.win.inProject, run: () => root.shell.need("instruments").openAdd() }, // lint-ok: a name or a code, not shown
        { id: "new-project", key: "Ctrl+N", label: qsTr("new project"), enabled: !root.win.inProject, run: () => root.win.askNewProject() }, // lint-ok: Ctrl+N, new-project are codes and key names, not shown
        { id: "new-user", key: "Ctrl+U", label: qsTr("new user"), enabled: !root.win.inProject, run: () => root.win.askNewUser() }, // lint-ok: Ctrl+U, new-user are codes and key names, not shown
        { id: "find-projects", key: "F3", label: qsTr("find"), enabled: !root.win.inProject && root.start.findField.visible, run: () => root.start.focusFind() }, // lint-ok: F3, find-projects are codes and key names, not shown
        { id: "find-runs", key: "F3", silent: true, enabled: root.win.inProject && Shell.section === "runs" && !root.shell.runsScreen?.opened, run: () => root.shell.runsScreen.focusFind() }, // lint-ok: a section code, not shown
        { id: "find-experiments", key: "F3", silent: true, enabled: root.win.inProject && Shell.section === "experiments" && !root.win.showsExperimentPage, run: () => root.shell.experiments.focusFind() }, // lint-ok: a section code, not shown
        { id: "clear-filter", key: "Esc", label: qsTr("clear the filter"), enabled: !root.win.inProject && root.start.query !== "", run: () => { root.start.clearFilter(); root.start.focusMain() } }, // lint-ok: Esc, clear-filter are codes and key names, not shown
        // Out of an empty find field first: back to the cards, as before.
        { id: "leave-find", key: "Esc", silent: true, enabled: !root.win.inProject && Shell.user !== "" && root.start.findField.field.activeFocus, run: () => root.start.focusMain() }, // lint-ok: a name or a code, not shown
        { id: "switch-user", key: "Esc", label: qsTr("switch user"), enabled: !root.win.inProject && Shell.user !== "", run: () => root.win.switchUser() }, // lint-ok: Esc, switch-user are codes and key names, not shown
        { id: "back", key: "Esc", silent: true, enabled: root.win.inProject, run: () => root.win.back() }, // lint-ok: a name or a code, not shown
        { id: "back-alt", key: "Alt+Left", silent: true, enabled: root.win.inProject, run: () => root.win.back() }, // lint-ok: a name or a code, not shown
        { id: "forward", key: "Forward", silent: true, enabled: root.win.inProject, run: () => root.win.forward() }, // lint-ok: name or code, not shown
        { id: "section-1", key: "1", silent: true, enabled: root.win.inProject, run: () => root.win.chooseSection("instruments") }, // lint-ok: codes, not shown
        { id: "section-2", key: "2", silent: true, enabled: root.win.inProject, run: () => root.win.chooseSection("experiments") }, // lint-ok: codes, not shown
        { id: "section-3", key: "3", silent: true, enabled: root.win.inProject, run: () => root.win.chooseSection("runs") }, // lint-ok: codes, not shown
        { id: "section-instruments", key: "Ctrl+1", silent: true, global: true, enabled: root.win.inProject, run: () => root.win.chooseSection("instruments") }, // lint-ok: codes, not shown
        { id: "section-experiments", key: "Ctrl+2", silent: true, global: true, enabled: root.win.inProject, run: () => root.win.chooseSection("experiments") }, // lint-ok: codes, not shown
        { id: "section-runs", key: "Ctrl+3", silent: true, global: true, enabled: root.win.inProject, run: () => root.win.chooseSection("runs") } // lint-ok: codes, not shown
    ]

    // What the status line says outside a project, by where the window is. The arrows, Enter and
    // Del are the cards' and users' own keys (`by`).
    set: root.win.selecting ? "select" // lint-ok: a name or a code, not shown
        : root.shell.nav.onUser ? "user" // lint-ok: a name or a code, not shown
        : root.win.blocked ? "blocked" // lint-ok: a name or a code, not shown
        : root.start.welcome ? "welcome" // lint-ok: a name or a code, not shown
        : root.start.noProjects ? "noProjects" // lint-ok: a name or a code, not shown
        : root.start.nothingFound ? "nothingFound" // lint-ok: a name or a code, not shown
        : "projects" // lint-ok: a name or a code, not shown
    sets: ({
        "select": [ // lint-ok: a name or a code, not shown
            { keys: [KeyLabels.enter], label: qsTr("choose"), by: "the users" }, // lint-ok: the users are codes and key names, not shown
            "new-user", // lint-ok: a name or a code, not shown
            { keys: [KeyLabels.del], label: qsTr("move to trash"), by: "the users" }, // lint-ok: the users are codes and key names, not shown
            { keys: KeyLabels.arrows, label: qsTr("move"), by: "the users" } // lint-ok: the users are codes and key names, not shown
        ],
        "user": [ // lint-ok: a name or a code, not shown
            { keys: [KeyLabels.enter], label: qsTr("show projects"), by: "the side bar" }, // lint-ok: the side bar are codes and key names, not shown
            "new-user", // lint-ok: a name or a code, not shown
            { keys: [KeyLabels.del], label: qsTr("move to trash"), by: "the side bar" }, // lint-ok: the side bar are codes and key names, not shown
            { keys: KeyLabels.vertical, label: qsTr("move"), by: "the side bar" } // lint-ok: the side bar are codes and key names, not shown
        ],
        "blocked": ["settings", "finder"], // lint-ok: a name or a code, not shown
        "welcome": ["new-user", "finder"], // lint-ok: a name or a code, not shown
        "noProjects": ["new-project", "new-user", "switch-user", "finder"], // lint-ok: a name or a code, not shown
        "nothingFound": ["clear-filter", "new-project"], // lint-ok: a name or a code, not shown
        "projects": [ // lint-ok: a name or a code, not shown
            { keys: [KeyLabels.enter], label: qsTr("open"), by: "the projects" }, // lint-ok: the projects are codes and key names, not shown
            "new-project", // lint-ok: a name or a code, not shown
            "find-projects", // lint-ok: a name or a code, not shown
            { keys: [KeyLabels.del], label: qsTr("move to trash"), by: "the projects" }, // lint-ok: the projects are codes and key names, not shown
            "switch-user", // lint-ok: a name or a code, not shown
            { keys: KeyLabels.arrows, label: qsTr("move"), by: "the projects" } // lint-ok: the projects are codes and key names, not shown
        ]
    })
}
