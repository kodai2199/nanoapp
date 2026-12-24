pragma Singleton
import QtQuick
import NanoApp.Bridge

// The words of the Plugins and Health pages: what the bridges say in codes, as sentences
// people read, each saying what to do.
QtObject {
    readonly property string gitPage: "https://git-scm.com/downloads" // lint-ok: an address, not words
    readonly property string uvPage: "https://docs.astral.sh/uv/getting-started/installation/" // lint-ok: an address, not words

    // A system code as its name.
    function systemName(code) {
        return code === "windows" ? qsTr("Windows")
            : code === "macos" ? qsTr("macOS")
            : code === "linux" ? qsTr("Linux") : code
    }

    // "Windows and Linux": the systems a plugin names (all or none of three: nothing to say).
    function systemsOnly(systems) {
        if (systems.length === 0 || systems.length >= 3)
            return ""
        const names = systems.map(code => systemName(code))
        return names.length === 1 ? qsTr("%1 only").arg(names[0]) : qsTr("%1 and %2").arg(names[0]).arg(names[1])
    }

    function supported(item) {
        return item.systems.length === 0 || item.systems.indexOf(Health.system) >= 0
    }

    // Where a plugin comes from, one line: "Git · v0.2.1 · main".
    function sourceLine(item) {
        const parts = []
        switch (item.sourceKind) {
        case "shipped":
            parts.push(qsTr("With NanoApp"))
            break
        case "checkout":
            parts.push(qsTr("In the checkout"))
            break
        case "git":
            parts.push(qsTr("Git"))
            break
        case "user":
            parts.push(qsTr("Your plugins folder"))
            break
        default:
            parts.push(qsTr("Folder"))
        }
        if (item.version !== "")
            parts.push("v" + item.version) // lint-ok: a version number, not words
        if (item.sourceKind === "git" && item.ref !== "")
            parts.push(item.ref)
        if (item.sourceKind === "folder" || item.sourceKind === "user")
            parts.push(item.path)
        const only = systemsOnly(item.systems)
        if (only !== "")
            parts.push(only)
        return parts.join(" · ")
    }

    // A plugin's state: `{status, text}` for the dot and its word.
    function state(item, progress) {
        // while it is prepared its problem still says "not read yet": the progress says more
        if (Messages.has(item.problem) && !(item.reading === "preparing" && item.env === "preparing")) {
            switch (item.problem.code) {
            case "plugin-reading":
                return { status: "busy", text: qsTr("Reading…") }
            case "plugin-mistake":
            case "plugin-endless":
            case "program-ended":
                return { status: "bad", text: qsTr("Its code has a mistake") }
            case "environment":
                return { status: "bad", text: qsTr("Could not be prepared") }
            case "manifest":
                return { status: "bad", text: qsTr("Its manifest cannot be read") }
            case "not-generated":
                return { status: "bad", text: qsTr("Not generated") }
            case "duplicate":
                return { status: "bad", text: qsTr("Ignored: same name as another") }
            default:
                return { status: "bad", text: qsTr("Cannot be used") }
            }
        }
        if (item.env === "preparing")
            return { status: "busy", text: ExperimentWords.preparing(progress, qsTr("Preparing…"), "") }
        if (!supported(item))
            return { status: "warn", text: qsTr("Not made for %1").arg(systemName(Health.system)) }
        if (item.env === "failed")
            return { status: "bad", text: qsTr("Could not be prepared") }
        if (item.env === "to-prepare")
            return { status: "warn", text: qsTr("To prepare") }
        return { status: "ok", text: qsTr("Ready") }
    }

    // Why a plugin is not ready: its problem, or why its environment failed.
    function stateDetail(item) {
        // "Reading…" and "Preparing…" say it all: nothing is wrong yet
        if (item.problem.code === "plugin-reading")
            return ""
        if (Messages.has(item.why))
            return Messages.said(item.why)
        return item.env === "failed" ? Messages.said(item.envProblem) : ""
    }

    // Where the plugin index came from, in one line: "List from 9 Dec, offline".
    function indexSource(index, language) {
        switch (index.source) {
        case "web":
            return qsTr("List from %1").arg(Format.day(index.day, false, language))
        case "cache":
            return qsTr("List from %1, offline").arg(Format.day(index.day, false, language))
        case "release":
            return qsTr("List that came with this version, offline")
        default:
            return ""
        }
    }

    // The state of an index entry that has no Install button.
    function indexState(entry) {
        switch (entry.state) {
        case "installed":
            return qsTr("Installed")
        case "builtin":
            return qsTr("Built in")
        case "needs":
            return qsTr("Needs NanoApp %1").arg(entry.minApp)
        default:
            return ""
        }
    }

    // The ⋯ menu of a plugin.
    function menuFor(item) {
        const entries = [{ id: "folder", text: qsTr("Show folder"), iconName: "folder-open" }] // lint-ok: folder, the id of a menu entry, not shown
        if (item.sourceKind === "git")
            entries.push({ id: "update", text: qsTr("Update"), iconName: "external-link" }) // lint-ok: update, the id of a menu entry, not shown
        if (!Messages.has(item.problem) && !item.author) // an author's: only its button, when it did not load
            entries.push({ id: "prepare", text: qsTr("Prepare again") }) // lint-ok: prepare, the id of a menu entry, not shown
        if (item.sourceKind === "shipped" || item.sourceKind === "checkout")
            entries.push({ id: item.hidden ? "show" : "hide", text: item.hidden ? qsTr("Show") : qsTr("Hide") }) // lint-ok: hide, the id of a menu entry, not shown
        if (item.sourceKind === "git" || item.sourceKind === "user" && item.problem.code !== "plugins-folder")
            entries.push({ separator: true }, { id: "remove", text: qsTr("Remove"), iconName: "trash-2", danger: true }) // lint-ok: remove, the id of a menu entry, not shown
        if (item.sourceKind === "folder")
            entries.push({ separator: true }, { id: "forget", text: qsTr("Forget"), iconName: "x" }) // lint-ok: forget, the id of a menu entry, not shown
        return entries
    }

    // What a Plugins action did, one sentence.
    function pluginDone(action, detail) {
        switch (action) {
        case "addFolder":
            return qsTr("Added the plugin in %1.").arg(detail)
        case "addGit":
            return qsTr("Added the plugin from Git.")
        case "update":
            return qsTr("Updated.")
        case "nothingNewer":
            return qsTr("There is no newer version of this plugin.")
        case "remove":
            return qsTr("The plugin is out of the list. Its folder is in the trash.")
        case "forget":
            return qsTr("Forgotten. Its folder was not touched.")
        case "hide":
            return qsTr("Hidden or shown again.")
        case "prepare":
            return qsTr("Ready.")
        case "checkUpdates":
            return Number(detail) > 0 ? qsTr("%n plugin can be updated.", "", Number(detail)) : qsTr("Every plugin from Git is up to date.")
        default:
            return ""
        }
    }

    // The Plugins page's banner (`Plugins.message`, a said problem): a failed build is said once, in the
    // plugin's own row; the banner points to it.
    function pluginBanner(message, items) {
        const failed = items.filter(item => item.env === "failed")
        if (message.code !== "environment" || failed.length === 0)
            return Messages.said(message)
        return failed.length === 1
            ? qsTr("The plugin “%1” could not be prepared. Its row says why.").arg(failed[0].name)
            : qsTr("Some plugins could not be prepared. Their rows say why.")
    }

    // What a build tool said (uv, the manifest reader), as its own quoted words, never inside one of ours:
    // " uv says: “...”", or "" when it said nothing.
    function toolSaid(detail, tool) {
        const said = toolLine(detail)
        return said !== "" ? " " + qsTr("%1 says: “%2”").arg(tool).arg(said) : ""
    }

    // The tool's lines as one: stripped, empty ones dropped, joined with a slash. uv's progress lines
    // before its first "error" are left out: they say nothing about what went wrong.
    function toolLine(detail) {
        const lines = String(detail ?? "").split("\n").map(line => line.trim()).filter(line => line !== "")
        const first = lines.findIndex(line => line.startsWith("error"))
        return (first > 0 ? lines.slice(first) : lines).join(" / ")
    }

    // A word for each state of a check: not colour alone.
    function checkState(state) {
        return state === "ok" ? qsTr("Fine")
            : state === "warning" ? qsTr("Warning")
            : state === "missing" ? qsTr("Problem")
            : qsTr("Look yourself")
    }

    function checkIcon(state) {
        return state === "ok" ? "check" // lint-ok: an icon name, not words
            : state === "warning" ? "triangle-alert" // lint-ok: an icon name, not words
            : state === "missing" ? "x" : "circle-question-mark" // lint-ok: an icon name, not words
    }

    // A plugin's name as shown: its index entry's words in the app's language, else its label.
    function pluginLabel(item) {
        return item.names[Language.language] ?? item.label
    }

    // A plugin's label from its name (a check names the plugin).
    function labelOf(name) {
        const found = Plugins.items.find(item => item.name === name)
        return found ? pluginLabel(found) : name
    }

    // One check as `{title, text, action, actionText, url}`: `action` is "open", or "icons".
    function check(entry) {
        const id = entry.id
        const details = entry.details
        const parts = id.split(":")
        const plugin = parts.length > 1 ? labelOf(parts[1]) : ""
        switch (entry.code) {
        case "uv-found":
            return { title: qsTr("uv"), text: qsTr("Version %1").arg(details[0]) }
        case "uv-missing":
            return { title: qsTr("uv"), text: qsTr("It is not installed, or it does not run. NanoApp needs it to prepare plugins."),
                action: "open", actionText: qsTr("How to install it"), url: uvPage } // lint-ok: open, an action code, not shown
        case "folder-writable":
            return { title: folderTitle(parts[1]), text: qsTr("%1 · can be written").arg(details[0]) }
        case "not-writable":
            return { title: folderTitle(parts[1]), text: qsTr("%1 · cannot be written: %2").arg(details[0]).arg(details[1] ?? "") }
        case "env-ready":
            return { title: plugin, text: qsTr("Its environment is ready.") }
        case "env-to-prepare":
            return { title: plugin, text: qsTr("Its environment is not prepared yet. Open the Plugins page and prepare it.") }
        case "env-failed":
        case "env-build-timeout":
        case "env-no-connection":
        case "env-network-timeout":
        case "env-lock-outdated":
        case "env-lock-missing":
        case "env-uv-missing":
        case "env-not-prepared":
            return { title: plugin, text: Messages.said(entry.problem) }
        case "env-unknown":
            return { title: plugin, text: qsTr("Its environment cannot be told from here.") }
        case "system-declared":
            return { title: plugin, text: qsTr("It says it is made for %1.").arg(systemName(details[0])) }
        case "system-not-declared":
            return { title: plugin, text: qsTr("It does not say it is made for %1; it says %2.").arg(systemName(details[0]))
                .arg(details.slice(1).map(code => systemName(code)).join(", ")) }
        case "requires-look":
            return { title: details[0], text: details[1] !== "" ? qsTr("%1 needs it: “%2”").arg(plugin).arg(details[1]) : qsTr("%1 needs it.").arg(plugin),
                action: details[2] !== "" ? "open" : "", actionText: qsTr("Open the page"), url: details[2] } // lint-ok: open, an action code, not shown
        case "git-found":
            return { title: qsTr("Git"), text: details[0] }
        case "git-missing":
            return { title: qsTr("Git"), text: qsTr("A plugin comes from Git, and Git is not installed."),
                action: "open", actionText: qsTr("How to install it"), url: gitPage } // lint-ok: open, an action code, not shown
        case "github-reachable":
            return { title: qsTr("GitHub"), text: qsTr("It can be reached.") }
        case "github-unreachable":
            return { title: qsTr("GitHub"), text: qsTr("It cannot be reached: plugins from Git and the look for a new version need it.") }
        default:
            return { title: id, text: entry.code }
        }
    }

    function folderTitle(key) {
        return key === "data" ? qsTr("Data folder") : key === "settings" ? qsTr("Settings folder") : qsTr("Log folder")
    }

    // What Health says it did or could not do, one sentence.
    function doctorDone(action, detail) {
        return action === "makeShortcuts" ? qsTr("The icons are made.") : action === "copyReport" ? qsTr("The report is copied.") : ""
    }
}
