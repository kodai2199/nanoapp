pragma ComponentBehavior: Bound
import QtQuick
import QtQml

// The keys of one place and the hints that tell them, declared once. `actions` is a list of
// `{id, key, label, enabled, run}`: `key` a sequence such as "Ctrl+N", "Esc", "F3" or "1"; `enabled`
// true by default; `silent: true` for a key told somewhere else than the status line; `global: true`
// for a chord that works wherever focus is, a text field included (once per press); `repeat: true`
// for a host key that runs again while held. `sets` names what the status line says in each state:
// a list of action ids, in the order shown, or `{keys, label, by}` for keys a list handles itself
// (`by` says which). `set` is the one in force. A hint is made from its action, so it cannot exist
// without its key, and a key with no hint (and not `silent`) is a `problem`: a test reads `problems`.
// The host calls `handle(event)` from its `Keys.onPressed`; the global ones need no host.
QtObject {
    id: root

    property var actions: []
    property var sets: ({})
    property string set
    // False while something floats above the host: no key runs.
    property bool enabled: true

    readonly property var _names: ({ "Esc": Qt.Key_Escape, "Del": Qt.Key_Delete, "Left": Qt.Key_Left, "Right": Qt.Key_Right, "Up": Qt.Key_Up, "Down": Qt.Key_Down, "Return": Qt.Key_Return, "Tab": Qt.Key_Tab, "Space": Qt.Key_Space, ",": Qt.Key_Comma, ".": Qt.Key_Period }) // lint-ok: key names of a sequence, not shown
    readonly property var _modifiers: ({ "Ctrl": Qt.ControlModifier, "Alt": Qt.AltModifier, "Meta": Qt.MetaModifier, "Shift": Qt.ShiftModifier }) // lint-ok: key names of a sequence, not shown
    readonly property int _compared: Qt.ControlModifier | Qt.AltModifier | Qt.MetaModifier

    // `sequence` as `{key, modifiers}`.
    function parse(sequence: string): var {
        const parts = sequence.split("+")
        const name = parts[parts.length - 1]
        let modifiers = 0
        for (const part of parts.slice(0, -1))
            modifiers |= root._modifiers[part] ?? 0
        let key = root._names[name] ?? 0
        if (key === 0 && /^F[0-9]+$/.test(name))
            key = Qt.Key_F1 + parseInt(name.substring(1)) - 1
        if (key === 0 && name.length === 1)
            key = name.toUpperCase().charCodeAt(0)
        return { key: key, modifiers: modifiers & root._compared }
    }

    // The caps of `sequence`, as the status line and the menus write them.
    function caps(sequence: string): string {
        const words = { "Ctrl": KeyLabels.ctrl, "Alt": KeyLabels.alt, "Esc": KeyLabels.esc, "Del": KeyLabels.del, "Return": KeyLabels.enter } // lint-ok: key names, not shown
        return sequence.split("+").map(part => words[part] ?? part).join(" ")
    }

    function _on(entry: var): bool {
        return entry.enabled !== false
    }

    function find(id: string): var {
        return root.actions.find(entry => entry.id === id)
    }

    // The hints of the set in force: `{keys, label}` for each, none for an action that is off.
    readonly property var hints: {
        const hints = []
        for (const item of root.sets[root.set] ?? []) {
            if (typeof item === "string") {
                const entry = root.find(item)
                if (entry && root._on(entry) && entry.label)
                    hints.push({ keys: [root.caps(entry.key)], label: entry.label })
            } else {
                hints.push({ keys: item.keys, label: item.label })
            }
        }
        return hints
    }

    // What is wrong with the declaration (empty when sound): a set naming no action, a list entry
    // saying nobody handles it, a key shown by no set.
    readonly property var problems: {
        const found = []
        const told = new Set()
        for (const name of Object.keys(root.sets)) {
            for (const item of root.sets[name]) {
                if (typeof item !== "string") {
                    if (!item.by)
                        found.push(name + ": '" + item.label + "' says no list handles it") // lint-ok: a message for tests, not shown
                } else if (!root.find(item)) {
                    found.push(name + ": no action " + item) // lint-ok: a message for tests, not shown
                } else {
                    told.add(item)
                }
            }
        }
        for (const entry of root.actions) {
            if (!entry.key || typeof entry.run !== "function")
                found.push((entry.id ?? "?") + ": no key or nothing to run") // lint-ok: a message for tests, not shown
            else if (!entry.silent && !told.has(entry.id))
                found.push(entry.id + ": its key " + entry.key + " is in no hint") // lint-ok: a message for tests, not shown
        }
        return found
    }

    // Run the first action `event` is the key of; false when none is on.
    function handle(event: var): bool {
        if (!root.enabled)
            return false
        for (const entry of root.actions) {
            if (entry.global || !entry.key || !root._on(entry))
                continue
            const want = root.parse(entry.key)
            if (event.key !== want.key || (event.modifiers & root._compared) !== want.modifiers)
                continue
            if (event.isAutoRepeat && !entry.repeat)
                return true
            entry.run()
            return true
        }
        return false
    }

    property Instantiator _shortcuts: Instantiator {
        model: root.actions.filter(entry => entry.global)
        delegate: Shortcut {
            required property var modelData
            sequence: modelData.key
            autoRepeat: false
            enabled: root.enabled && root._on(modelData)
            onActivated: modelData.run()
        }
    }
}
