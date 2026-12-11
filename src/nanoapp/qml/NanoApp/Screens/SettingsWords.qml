pragma Singleton
import QtQuick
import NanoApp.Bridge

// The words of the Plugins, Doctor and Updates pages: what the bridges say in codes, as sentences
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
        return item.systems.length === 0 || item.systems.indexOf(Doctor.system) >= 0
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
    function state(item) {
        if (item.problem !== "") {
            switch (item.problemCode ?? "") {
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
            return { status: "busy", text: qsTr("Preparing…") }
        if (!supported(item))
            return { status: "warn", text: qsTr("Not made for %1").arg(systemName(Doctor.system)) }
        if (item.env === "failed")
            return { status: "bad", text: qsTr("Could not be prepared") }
        if (item.env === "to-prepare")
            return { status: "warn", text: qsTr("To prepare") }
        return { status: "ok", text: qsTr("Ready") }
    }


    // `“a”, “b”`: names in a sentence, in the order they were given.
    function quoted(names) {
        return names.map(name => qsTr("“%1”").arg(name)).join(", ")
    }

    // One note the core made about a plugin, said in the app's language (not a problem: the
    // plugin works, a suggestion or a text just goes unused).
    function noteText(note) {
        const near = note.nearest !== undefined && note.nearest !== ""
        const experiments = note.experiments === undefined ? "" : note.experiments.join(", ")
        switch (note.code) {
        case "plugin-missing": {
            const wanted = quoted(note.analyses.map(name => note.plugin + ":" + name))
            return near
                ? qsTr("The plugin “%1” is not installed (the nearest is “%2”). Suggestions left out: %3, in %4.").arg(note.plugin).arg(note.nearest).arg(wanted).arg(experiments)
                : qsTr("The plugin “%1” is not installed. Suggestions left out: %2, in %3.").arg(note.plugin).arg(wanted).arg(experiments)
        }
        case "analysis-missing": {
            const wanted = quoted([note.plugin + ":" + note.analysis])
            return near
                ? qsTr("The plugin “%1” has no analysis “%2” (the nearest is “%3”). Suggestion left out: %4, in %5.").arg(note.plugin).arg(note.analysis).arg(note.nearest).arg(wanted).arg(experiments)
                : qsTr("The plugin “%1” has no analysis “%2”. Suggestion left out: %3, in %4.").arg(note.plugin).arg(note.analysis).arg(wanted).arg(experiments)
        }
        case "language":
            return note.languages.length === 1
                ? qsTr("Some texts are in %1, a language the app does not have (it has %2). Those texts are never shown.").arg(quoted(note.languages)).arg(quoted(note.app))
                : qsTr("Some texts are in %1, languages the app does not have (it has %2). Those texts are never shown.").arg(quoted(note.languages)).arg(quoted(note.app))
        default:
            return note.text
        }
    }

    // A plugin's notes, one per line ("" for none).
    function notesText(item) {
        return item.notes.map(note => noteText(note)).join("\n")
    }

    // What a build tool said (uv, the manifest reader), as its own quoted words, never inside one of ours:
    // " uv says: “...”", or "" when it said nothing.
    function toolSaid(detail, tool) {
        const said = toolLine(detail)
        return said !== "" ? " " + qsTr("%1 says: “%2”").arg(tool).arg(said) : ""
    }

    // What a process or a driver said, as its own quoted words, never inside one of ours: " The driver says: “...”"
    // (`text` a string or the lines of one), or "" when it said nothing.
    function ownWords(text, who) {
        // a list from Python (the lines of a traceback) is list-like, not a JS array: `String()` would join it with ","
        const list = text !== null && typeof text === "object" && typeof text.length === "number"
        const lines = list ? Array.from(text) : String(text ?? "").split("\n")
        const said = lines.map(line => String(line).trim()).filter(line => line !== "").join(" / ")
        return said !== "" ? " " + qsTr("%1 says: “%2”").arg(who).arg(said) : ""
    }

    // " (exit code 3)", or "" when the exit code is not known.
    function exitNote(code) {
        return code !== undefined && code !== null ? " " + qsTr("(exit code %1)").arg(code) : ""
    }

    // The tool's lines as one: stripped, empty ones dropped, joined with a slash. uv's progress lines
    // before its first "error" are left out: they say nothing about what went wrong.
    function toolLine(detail) {
        const lines = String(detail ?? "").split("\n").map(line => line.trim()).filter(line => line !== "")
        const first = lines.findIndex(line => line.startsWith("error"))
        return (first > 0 ? lines.slice(first) : lines).join(" / ")
    }

    // Why a plugin cannot be used, said in the app's language: `item` has the core's `problem` sentence and
    // its `problemCode`, `problemFacts` (a plugin, a driver of the bench or an experiment of the list). A problem
    // without a code, or one nobody worded, shows as the core wrote it.
    function problemText(item) {
        const facts = item.problemFacts ?? {}
        switch (item.problemCode ?? "") {
        case "manifest":
            return qsTr("Its manifest cannot be read.") + toolSaid(facts.detail ?? "", qsTr("The manifest reader"))
        case "environment":
            return envText(facts.cause ?? "", facts.detail ?? "")
        case "not-generated":
            return qsTr("%1 is not in the generated part of its manifest. Run “python -m nanoapp_sdk sync” in %2.").arg(facts.ref).arg(facts.folder)
        case "duplicate":
            return qsTr("%1 is already provided by %2; this folder is ignored.").arg(facts.name).arg(facts.other)
        case "wrong-system":
            return qsTr("%1 is not made for %2; it is made for %3.").arg(facts.plugin).arg(systemName(facts.system))
                .arg(facts.systems.length > 0 ? facts.systems.map(code => systemName(code)).join(", ") : qsTr("no system"))
        case "ended-first":
            return qsTr("The plugin’s process was ended before it started.")
        case "cannot-start":
            return qsTr("The plugin’s process could not be started.") + ownWords(facts.detail, qsTr("The system"))
        case "exited-early":
            return qsTr("The plugin’s process ended before it was ready%1.").arg(exitNote(facts.exit_code)) + ownWords(facts.tail, qsTr("The process"))
        case "no-hello":
            return qsTr("The plugin’s process did not answer within %1 s of starting and was stopped.").arg(facts.seconds) + ownWords(facts.tail, qsTr("The process"))
        case "start-timeout":
            return qsTr("The plugin’s process did not start within %1 s.").arg(facts.seconds)
        case "protocol":
            return qsTr("The plugin’s environment was built with an older SDK (it speaks protocol %1, this app speaks %2). Prepare the plugin again to rebuild it.").arg(facts.found ?? "?").arg(facts.expected)
        case "bad-hello":
            return qsTr("The first message of the plugin’s process could not be read.") + ownWords(facts.detail, qsTr("The reader"))
        case "manifest-differs":
            return qsTr("The manifest of “%1” no longer matches its code (differs in: %2). Run “python -m nanoapp_sdk sync” in %3.").arg(facts.name).arg((facts.fields ?? []).join(", ")).arg(facts.folder)
        case "not-running":
            return qsTr("The plugin’s process is not running%1.").arg(exitNote(facts.exit_code)) + ownWords(facts.tail, qsTr("The process"))
        case "call-timeout":
            return qsTr("The plugin’s process did not answer “%1” within %2 s.").arg(facts.method).arg(facts.seconds)
        case "call-quiet":
            return qsTr("The plugin’s process said nothing for %1 s while it was asked “%2”.").arg(facts.seconds).arg(facts.method)
        case "died-waiting":
            return qsTr("The plugin’s process ended while it was asked “%1”%2.").arg(facts.method).arg(exitNote(facts.exit_code)) + ownWords(facts.tail, qsTr("The process"))
        case "process-ended":
            return qsTr("The plugin’s process ended%1.").arg(exitNote(facts.exit_code)) + ((facts.last ?? "") !== "" ? " " + qsTr("Its last line: “%1”").arg(facts.last) : "")
        case "connect-timeout":
        case "search-timeout":
            return qsTr("Nothing answered within %1 s.").arg(facts.seconds)
        case "identify-timeout":
            return qsTr("It did not answer its check within %1 s.").arg(facts.seconds)
        case "identify-failed":
            return qsTr("Its check failed.") + ownWords(facts.detail, qsTr("The plugin"))
        case "closing":
            return qsTr("The instruments are being closed.")
        case "cancelled":
            return qsTr("The search was cancelled.")
        case "driver-said":
            return qsTr("The plugin says: “%1”").arg(facts.detail)
        case "unexpected":
            return qsTr("An unexpected error (%1).").arg(facts.type) + ownWords(facts.detail, qsTr("The app"))
        case "not-declared":
            return qsTr("The plugin “%1” is not declared for %2; it may not work here.").arg(facts.plugin).arg(systemName(facts.system))
        case "plugin-unusable":
            return qsTr("The plugin “%1” cannot be used; Settings, Plugins says why.").arg(facts.plugin)
        case "no-plugin":
            return qsTr("There is no plugin named “%1”. Plugins found: %2.").arg(facts.plugin).arg(facts.found.length > 0 ? facts.found.join(", ") : qsTr("none"))
        case "no-entry":
            return facts.entry !== ""
                ? qsTr("The plugin “%1” has no %2 entry “%3”. Its entries: %4.").arg(facts.plugin).arg(kindName(facts.kind)).arg(facts.entry).arg(entryList(facts.have))
                : qsTr("The plugin “%1” has no %2 entry. Its entries: %3.").arg(facts.plugin).arg(kindName(facts.kind)).arg(entryList(facts.have))
        case "many-entries":
            return qsTr("The plugin “%1” has several %2 entries; name one as “%1:module:object”. They are: %3.").arg(facts.plugin).arg(kindName(facts.kind)).arg(facts.refs.join(", "))
        default:
            return item.problem
        }
    }

    // The same problem in a few words, for a card with two short lines (the whole sentence is `problemText`).
    // A problem without a code, or one nobody worded, is the core's sentence: the card elides it.
    function problemShort(item) {
        const facts = item.problemFacts ?? {}
        switch (item.problemCode ?? "") {
        case "manifest":
            return qsTr("Manifest cannot be read")
        case "environment":
            return envShort(facts.cause ?? "")
        case "not-generated":
            return qsTr("Manifest not synced")
        case "duplicate":
            return qsTr("Duplicate plugin")
        case "wrong-system":
            return qsTr("Not made for %1").arg(systemName(facts.system))
        case "ended-first":
            return qsTr("Not started")
        case "cannot-start":
            return qsTr("Process could not start")
        case "exited-early":
        case "died-waiting":
        case "process-ended":
            return qsTr("Process ended")
        case "no-hello":
        case "start-timeout":
            return qsTr("Process did not start")
        case "protocol":
            return qsTr("Environment has an old SDK")
        case "bad-hello":
            return qsTr("Process not understood")
        case "manifest-differs":
            return qsTr("Manifest out of date")
        case "not-running":
            return qsTr("Process not running")
        case "call-timeout":
        case "call-quiet":
        case "connect-timeout":
        case "search-timeout":
            return qsTr("No answer in time")
        case "identify-timeout":
            return qsTr("No answer to its check")
        case "identify-failed":
            return qsTr("Its check failed")
        case "closing":
            return qsTr("Being closed")
        case "cancelled":
            return qsTr("Cancelled")
        case "driver-said":
            return qsTr("The plugin says: “%1”").arg(facts.detail)
        case "unexpected":
            return qsTr("Unexpected error")
        case "not-declared":
            return qsTr("Not declared for %1").arg(systemName(facts.system))
        case "plugin-unusable":
            return qsTr("Plugin not usable")
        case "no-plugin":
            return qsTr("Plugin “%1” is missing").arg(facts.plugin)
        case "no-entry":
            return qsTr("No %1 entry").arg(kindName(facts.kind))
        case "many-entries":
            return qsTr("Several %1 entries").arg(kindName(facts.kind))
        default:
            return item.problem
        }
    }

    // An environment's failure in a few words: the whole of it is `envText`.
    function envShort(cause) {
        switch (cause) {
        case "uv-missing":
            return qsTr("uv is not installed")
        case "lock-outdated":
            return qsTr("Lock file out of date")
        case "lock-missing":
            return qsTr("No lock file")
        case "build-timeout":
            return qsTr("Build took too long")
        default:
            return qsTr("Environment not built")
        }
    }

    function entryList(refs) {
        return refs.length > 0 ? refs.join(", ") : qsTr("none")
    }

    function kindName(kind) {
        return kind === "driver" ? qsTr("driver") : kind === "analysis" ? qsTr("analysis") : qsTr("experiment")
    }

    // Why an environment could not be built: its `cause` (a Plugins refusal code) and what uv said.
    function envText(cause, detail) {
        switch (cause) {
        case "uv-missing":
            return qsTr("uv is not installed, and NanoApp needs it to prepare a plugin.")
        case "lock-outdated":
            return qsTr("Its lock file is out of date. Run “uv lock” in its folder, then prepare it again.")
        case "lock-missing":
            return qsTr("It has no lock file. Run “uv lock” in its folder, then prepare it again.")
        case "build-timeout":
            return qsTr("Building its environment took too long and was stopped.") + toolSaid(detail, qsTr("uv"))
        default:
            return qsTr("Its environment could not be built.") + toolSaid(detail, qsTr("uv"))
        }
    }

    // Why a plugin is not ready, when it says (the manifest's, or the environment's). The state already
    // says what is wrong with a manifest, so its why gives only what the reader said (the quote).
    function stateDetail(item) {
        if (item.problem === "")
            return item.env === "failed" ? envText(item.envCause, item.envDetail) : ""
        const said = item.problemCode === "manifest" ? toolSaid(item.problemFacts?.detail ?? "", qsTr("The manifest reader")) : ""
        return said !== "" ? said.trim() : problemText(item)
    }

    // The ⋯ menu of a plugin.
    function menuFor(item) {
        const entries = [{ id: "folder", text: qsTr("Show folder"), iconName: "folder-open" }] // lint-ok: folder, the id of a menu entry, not shown
        if (item.sourceKind === "git")
            entries.push({ id: "update", text: qsTr("Update"), iconName: "external-link" }) // lint-ok: update, the id of a menu entry, not shown
        if (item.problem === "")
            entries.push({ id: "prepare", text: qsTr("Prepare again") }) // lint-ok: prepare, the id of a menu entry, not shown
        if (item.sourceKind === "shipped" || item.sourceKind === "checkout")
            entries.push({ id: item.hidden ? "show" : "hide", text: item.hidden ? qsTr("Show") : qsTr("Hide") }) // lint-ok: hide, the id of a menu entry, not shown
        if (item.sourceKind === "git")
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

    // A Plugins refusal or failure (`message`: `{action, code, detail}`), one sentence.
    // The Plugins page's banner: a failed build is said once, in the plugin's own row; the banner points to it.
    function pluginBanner(message, items) {
        const building = ["uv-missing", "lock-outdated", "lock-missing", "build-failed", "build-timeout"] // lint-ok: refusal codes, not shown
        const failed = items.filter(item => item.env === "failed")
        if (!building.includes(message.code) || failed.length === 0)
            return pluginMessage(message)
        return failed.length === 1
            ? qsTr("The plugin “%1” could not be prepared. Its row says why.").arg(failed[0].name)
            : qsTr("Some plugins could not be prepared. Their rows say why.")
    }

    function pluginMessage(message) {
        const detail = message.detail ?? ""
        switch (message.code) {
        case "no-manifest":
            return qsTr("That folder holds no NanoApp plugin: its pyproject.toml has no [tool.nanoapp] table.")
        case "bad-manifest":
        case "unreadable":
            return qsTr("The plugin’s manifest cannot be read.") + toolSaid(detail, qsTr("The manifest reader"))
        case "exists":
            return qsTr("That plugin is in the list already.")
        case "not-found":
            return qsTr("That plugin is not in the list any more. Look for it again.")
        case "git-missing":
            return qsTr("Git is not installed. Install it (the Doctor page says how), then try again.")
        case "git-failed":
            return qsTr("Git could not do it: %1").arg(detail)
        case "not-git":
            return qsTr("This plugin did not come from Git, so it has nothing to update.")
        case "not-folder":
            return qsTr("This plugin was not added from a folder, so it cannot be forgotten.")
        case "trash-failed":
            return qsTr("Its folder could not be moved to the trash, so it stays: %1").arg(detail)
        case "shipped":
            return qsTr("A plugin that comes with NanoApp cannot be removed. Hide it instead.")
        case "uv-missing":
            return qsTr("uv is not installed, and NanoApp needs it to prepare a plugin. The Doctor page says how to install it.")
        case "lock-outdated":
            return qsTr("The plugin’s lock file is out of date. Ask its author for a new one, or run “uv lock” in its folder, then prepare it again.")
        case "lock-missing":
            return qsTr("The plugin has no lock file. Ask its author for one, or run “uv lock” in its folder, then prepare it again.")
        case "build-failed":
            return qsTr("The plugin’s environment could not be built.") + toolSaid(detail, qsTr("uv"))
        case "build-timeout":
            return qsTr("Building the plugin’s environment took too long and was stopped.") + toolSaid(detail, qsTr("uv"))
        case "cancelled":
            return qsTr("Preparing was stopped.")
        case "busy":
            return qsTr("Something else is still being done. Try again when it ends.")
        case "in-use":
            return qsTr("A run or the queue is using this plugin. Try again when it ends.")
        case "invalid":
            return detail === "" ? qsTr("Type an address first.") : qsTr("That address or folder cannot be used.")
        case "not-writable":
            return qsTr("NanoApp cannot write in its settings folder: %1").arg(detail)
        case "os-error":
            return qsTr("The system refused: %1").arg(detail)
        default:
            return qsTr("Something went wrong: %1").arg(detail)
        }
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

    // A plugin's label from its name (a check names the plugin).
    function labelOf(name) {
        const found = Plugins.items.find(item => item.name === name)
        return found ? found.label : name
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
        case "env-lock-outdated":
        case "env-lock-missing":
        case "env-uv-missing":
            return { title: plugin, text: envText(entry.code.slice(4), details[0] ?? "") }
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

    // What Doctor says it did or could not do, one sentence.
    function doctorDone(action, detail) {
        return action === "makeShortcuts" ? qsTr("The icons are made.") : action === "copyReport" ? qsTr("The report is copied.") : ""
    }

    function doctorMessage(message) {
        const detail = message.detail ?? ""
        switch (message.code) {
        case "zip-install":
            return qsTr("This copy of NanoApp runs from where you unpacked it, so it makes no icons. Start it from there.")
        case "busy":
            return qsTr("The checks are still running. Try again when they end.")
        case "os-error":
        case "not-writable":
            return qsTr("The icons could not be made: %1").arg(detail)
        default:
            return qsTr("Something went wrong: %1").arg(detail)
        }
    }

    // An Updates refusal or failure (`message`: `{action, code, detail}`), one sentence.
    function updateMessage(message) {
        const detail = message.detail ?? ""
        switch (message.code) {
        case "busy":
            return qsTr("A run or the queue is going. Update when it ends.")
        case "no-update":
            return qsTr("There is no new version to update to.")
        case "not-self":
            return qsTr("NanoApp cannot update itself here. Use the command or the page shown.")
        case "not-prepared":
            return qsTr("No update was ready to start. Try Update again.")
        case "no-previous":
        case "no-constraints":
            return qsTr("NanoApp could not get what it needs to update safely: %1").arg(detail)
        case "not-writable":
            return qsTr("NanoApp cannot write in its settings folder: %1").arg(detail)
        case "os-error":
            return qsTr("The system refused: %1").arg(detail)
        default:
            return qsTr("Something went wrong: %1").arg(detail)
        }
    }
}
