pragma ComponentBehavior: Bound
import QtQuick
import NanoApp.Controls
import NanoApp.Bridge

// What the finder lists as commands and what running one does: the window's actions by name, with
// the commands of the run and the queue while they can act.
QtObject {
    id: root

    required property var win

    readonly property bool runsOpened: Shell.section === "runs" && Runs.opened.folder !== undefined && Runs.opened.outcome !== "running"

    // Commands of a run and the queue, only while they can act (the finder lists them as they are).
    readonly property var runCommands: {
        if (!root.win.inProject)
            return []
        const list = []
        const free = !Run.view.busy && Run.leaving === "" && !Queue.on
        for (const offer of Experiments.offers) {
            if (offer.canStart && free)
                list.push({ id: "experiment-start:" + offer.ref, title: qsTr("Start %1").arg(offer.name) }) // lint-ok: experiment-start: is a command's id, not shown
        }
        for (const offer of Experiments.offers) {
            if (!Messages.has(offer.problem))
                list.push({ id: "experiment-open:" + offer.ref, title: qsTr("Open %1").arg(offer.name) }) // lint-ok: experiment-open: is a command's id, not shown
        }
        const asking = Run.leaving !== ""
        if (Run.view.busy && !asking)
            list.push({ id: "run-stop", title: qsTr("Stop the run") }) // lint-ok: run-stop is a command's id, not shown
        if (Run.view.state === "running" && !asking)
            list.push({ id: "run-pause", title: qsTr("Pause") }) // lint-ok: run-pause is a command's id, not shown
        if (Run.view.state === "paused" && !asking)
            list.push({ id: "run-resume", title: qsTr("Resume") }) // lint-ok: run-resume is a command's id, not shown
        if (Run.experiment.ref !== undefined && !asking && (Run.canStart || Run.view.busy || Queue.on))
            list.push({ id: "queue-add", title: qsTr("Add to queue") }) // lint-ok: queue-add is a command's id, not shown
        if (!Queue.on && !Run.view.busy && !asking && Queue.waiting > 0)
            list.push({ id: "queue-run", title: qsTr("Run the queue") }) // lint-ok: queue-run is a command's id, not shown
        if ((root.runsOpened || (Shell.section !== "runs" && Run.runShown && Run.view.outcome !== "")) && !Run.view.busy && !asking) {
            list.push({ id: "export-csv", title: qsTr("Export as CSV") }, // lint-ok: export-csv is a command's id, not shown
                { id: "export-feather", title: qsTr("Export as Feather") }, // lint-ok: export-feather is a command's id, not shown
                { id: "export-png", title: qsTr("Export as PNG") }) // lint-ok: export-png is a command's id, not shown
        }
        return list
    }

    onRunCommandsChanged: root.register()

    // A command of a run: true when `id` was one.
    function runRunCommand(id) {
        if (id.startsWith("experiment-start:")) {
            Experiments.open(id.substring(17))
            root.win.shell.need("experimentPage").start()  // lint-ok: a screen name, not shown
        } else if (id.startsWith("experiment-open:")) {
            Experiments.open(id.substring(16))
        } else if (id === "run-stop") {
            Run.stop()
        } else if (id === "run-pause") {
            Run.pause()
        } else if (id === "run-resume") {
            Run.resume()
        } else if (id === "queue-add") {
            Navigator.showPage()
            root.win.changed()
            root.win.shell.need("experimentPage").addToQueue()  // lint-ok: a screen name, not shown
        } else if (id === "queue-run") {
            // a held queue is let go only where what it says can be read
            if (Queue.held.code !== undefined)
                Navigator.open("queue", {})  // lint-ok: a name or a code, not shown
            else
                Queue.run()
        } else if (id.startsWith("export-")) {
            root.runsOpened ? Runs.export(Runs.opened.folder, id.substring(7)) : Run.export(id.substring(7))
        } else {
            return false
        }
        return true
    }

    function runCommand(id) {
        if (id.startsWith("section-")) {
            root.win.chooseSection(id.substring(8))
            return
        }
        if (root.runRunCommand(id))
            return
        if (id === "new-project") {
            root.win.askNewProject()
        } else if (id === "new-user") {
            root.win.askNewUser()
        } else if (id === "switch-user") {
            root.win.switchUser()
        } else if (id === "settings") {
            Navigator.open("settings", {}) // lint-ok: a name or a code, not shown
        } else if (id === "new-plugin") {
            Navigator.open("settings", { newPlugin: true }) // lint-ok: a name or a code, not shown
        } else if (id === "help") {
            Navigator.open("help", {}) // lint-ok: a name or a code, not shown
        } else if (id === "instruments-add") {
            root.win.shell.need("instruments").openAdd()  // lint-ok: a screen name, not shown
        } else if (id === "instruments-search") {
            root.win.shell.need("instruments").searchInstruments()  // lint-ok: a screen name, not shown
        } else if (id === "instruments-connect") {
            Instruments.connectAll()
        } else if (id === "instruments-disconnect") {
            Instruments.disconnectAll()
        } else if (id === "instruments-zero") {
            Instruments.zero()
        } else if (id.startsWith("scheme-")) {
            Shell.setScheme(id.substring(7))
        } else if (id.startsWith("language-")) {
            Language.setLanguage(id.substring(9))
        }
    }

    function register() {
        const commands = [
            { id: "new-project", title: qsTr("New project") },  // lint-ok: new-project are codes or formats, not shown
            { id: "new-user", title: qsTr("New user") },  // lint-ok: new-user are codes or formats, not shown
            { id: "new-plugin", title: qsTr("New plugin…") },  // lint-ok: new-plugin is a command id, not shown
            { id: "help", title: qsTr("Help") }, // lint-ok: help is a command id, not shown
        { id: "settings", title: qsTr("Settings") },  // lint-ok: settings are codes or formats, not shown
            { id: "scheme-light", title: qsTr("Appearance: Light") },  // lint-ok: scheme-light are codes or formats, not shown
            { id: "scheme-dark", title: qsTr("Appearance: Dark") },  // lint-ok: scheme-dark are codes or formats, not shown
            { id: "scheme-system", title: qsTr("Appearance: Follow the system") }  // lint-ok: scheme-system are codes or formats, not shown
        ]
        if (Instruments.active) {
            commands.push({ id: "instruments-add", title: qsTr("Add instrument") },  // lint-ok: instruments-add are codes or formats, not shown
                          { id: "instruments-search", title: qsTr("Search for instruments") }, // lint-ok: instruments-search is a code or format, not shown
                          { id: "instruments-connect", title: qsTr("Connect all") },  // lint-ok: instruments-connect are codes or formats, not shown
                          { id: "instruments-disconnect", title: qsTr("Disconnect all") },  // lint-ok: instruments-disconnect are codes or formats, not shown
                          { id: "instruments-zero", title: qsTr("All outputs to 0 V") })  // lint-ok: instruments-zero are codes or formats, not shown
        }
        for (const entry of Language.languages)
            commands.push({ id: "language-" + entry.code, title: qsTr("Language: %1").arg(entry.name) })  // lint-ok: language- is a code or a format, not shown
        if (!root.win.inProject && Shell.user !== "")
            commands.push({ id: "switch-user", title: qsTr("Switch user") })  // lint-ok: switch-user is a command id, not shown
        if (root.win.inProject) {
            commands.push({ id: "section-overview", title: qsTr("Go to the overview") }, // lint-ok: section-overview is a code, not shown
                          { id: "section-instruments", title: qsTr("Go to the instruments") }, // lint-ok: section-instruments are codes or formats, not shown
                          { id: "section-experiments", title: qsTr("Go to experiments") }, // lint-ok: section-experiments are codes or formats, not shown
                          { id: "section-runs", title: qsTr("Go to runs") }) // lint-ok: section-runs are codes or formats, not shown
        }
        commands.push(...root.runCommands)
        Finder.setCommands(commands)
    }

    function goTo(entry) {
        if (entry.kind === "command")
            root.runCommand(entry.command)
        else if (entry.kind === "run")
            root.win.openRun(entry)
        else
            Finder.go(entry)
        root.win.changed()
    }
}
