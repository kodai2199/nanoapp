pragma ComponentBehavior: Bound
import QtQuick
import NanoApp.Bridge
import NanoApp.Screens

// The instruments an experiment uses, as rows of its Instruments card, and the readings that stay on while
// a run is held. Not drawn: the page reads `rows` and `held`. Rows are kept while equal: a reading that did
// not change never rebuilds the card, so a focused "Go to bench" stays.
Item {
    id: root
    required property var experiment
    // the run is this experiment's: its roles, else the experiment's own
    required property bool mine
    property var rows: []

    // Where the outputs of a held run stay: each role it uses, with its first reading that has a number.
    readonly property var held: root.usedEntries().map(name => {
        const entry = Bench.roles.find(item => item.name === name)
        const reading = entry ? entry.readings.find(item => !isNaN(parseFloat(item.value))) : undefined
        return reading ? { role: BenchWords.roleNameOf(Bench.roles, name), value: reading.value, unit: reading.unit } : null
    }).filter(item => item !== null)

    // The bench's entries of a role: the role itself, or `sources[0]`, `sources[1]` for a list (none yet: the role).
    // A list or optional role the form holds picks of: only the entries of the channels it picks (none: none).
    function entriesOf(name) {
        const found = Bench.roles.filter(item => item.role === name)
        const picks = Run.picks[name]
        const shape = (root.experiment.roles ?? []).find(item => item.name === name)?.shape
        if (picks !== undefined && (shape === "list" || shape === "optional"))
            return found.filter(item => picks.some(pick => pick.channel === item.channel)).map(item => item.name)
        return found.length > 0 ? found.map(item => item.name) : [name]
    }

    // The bench entries of every role the experiment uses, in order.
    function usedEntries() {
        // another experiment's page shows its own roles, not the run's
        const names = root.mine ? Run.usedRoles : (root.experiment.roles ?? []).map(item => item.name)
        return names.map(name => root.entriesOf(name)).reduce((all, entries) => all.concat(entries), [])
    }

    // A role's readings on one line: a channel that only reads, and whose kind names its readings,
    // says "X 1.20 mV · Phase 14.0 deg"; the others say "set ... · measured ...".
    function readingsOf(entry, rich) {
        const named = (entry.readingsSi ?? []).some(item => item.label !== "")
        const sets = entry.readings.some(item => item.set)
        return named && !sets ? BenchWords.readingsRow(entry.readingsSi, rich) : BenchWords.readingsLine(entry.readings, rich)
    }
    // One role of the bench, as a row of the instruments card.
    function roleRow(name) {
        const entry = Bench.roles.find(item => item.name === name)
        if (!entry || entry.channel === "")
            return { role: BenchWords.roleNameOf(Bench.roles, name), instrument: "", channel: "", limits: "", simulated: false, noLimits: false,
                readings: "", readingsRich: "", problem: entry && entry.missingCode !== "" ? BenchWords.missingText(entry) : qsTr("no channel chosen") }
        const choice = entry.choices.find(item => item.value === entry.channel)
        const limits = entry.limitsState === "set" ? BenchWords.limitsLine(entry.limits) : ""
        return { role: BenchWords.roleNameOf(Bench.roles, name), instrument: choice ? choice.instrument : entry.channel.split(":")[0],
            channel: choice ? choice.channel : "", limits: limits, simulated: choice ? choice.simulated : false,
            noLimits: entry.accepted, problem: "",
            readings: root.readingsOf(entry, false), readingsRich: root.readingsOf(entry, true) }
    }

    // Where the outputs of a held run stay: each role it uses, with its first reading that has a number.
    readonly property var heldRoles: root.usedEntries().map(name => {
        const entry = Bench.roles.find(item => item.name === name)
        const reading = entry ? entry.readings.find(item => !isNaN(parseFloat(item.value))) : undefined
        return reading ? { role: BenchWords.roleNameOf(Bench.roles, name), value: reading.value, unit: reading.unit } : null
    }).filter(item => item !== null)

    function sync() {
        const next = root.usedEntries().map(name => root.roleRow(name))
        if (JSON.stringify(next) !== JSON.stringify(root.rows))
            root.rows = next
    }

    Connections {
        target: Run
        function onUsedRolesChanged() { root.sync() }
        function onRunShownChanged() { root.sync() }
        function onPicksChanged() { root.sync() }
    }
    Connections {
        target: Bench
        function onRolesChanged() { root.sync() }
    }
    Connections {
        target: Language
        function onLanguageChanged() { root.sync() }
    }
}
