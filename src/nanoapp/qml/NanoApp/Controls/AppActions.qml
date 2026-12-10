pragma ComponentBehavior: Bound
import QtQuick
import QtQml

// The keys of one place and the hints that tell them, declared once. `actions` is a list of
// `{id, key, label, enabled, run}`: `key` is a sequence such as "Ctrl+N", "Esc", "F3" or "1"; `enabled`
// is true by default; `shown` (default: `enabled`) says whether its hint shows, for a key that works
// only sometimes but is always told; `silent: true` is a key told somewhere else than the status line;
// `global: true` is a chord that works wherever focus is, text field included (once per press);
// `repeat: true` lets a host key run again while held. `sets` names what the status line says in each
// state: a list of action ids, in the order shown, of `{ids, label}` (the keys of those actions under
// a label of the set's own), or of `{keys, label, by}` (keys a list or a widget handles itself; `by`
// says which). `set` is the one in force. `inherit` is the kit of the window around: its actions
// may be named in the sets (and are run by the window, not here). A hint is made from its action,
// so it cannot exist without its key; a key with no hint (and not `silent`) is a `problem`: a test
// reads `problems`.
// The host calls `handle(event)` from its `Keys.onPressed`; the global ones need no host.
QtObject {
    id: root

    property var actions: []
    property var sets: ({})
    property string set
    property var inherit: null
    // False while something floats above the host: no key runs.
    property bool enabled: true

    readonly property var _names: ({ "Esc": Qt.Key_Escape, "Del": Qt.Key_Delete, "Left": Qt.Key_Left, "Right": Qt.Key_Right, "Up": Qt.Key_Up, "Down": Qt.Key_Down, "Return": Qt.Key_Return, "Enter": Qt.Key_Return, "Tab": Qt.Key_Tab, "Space": Qt.Key_Space, ",": Qt.Key_Comma, ".": Qt.Key_Period }) // lint-ok: key names of a sequence, not shown
    readonly property var _modifiers: ({ "Ctrl": Qt.ControlModifier, "Alt": Qt.AltModifier, "Meta": Qt.MetaModifier, "Shift": Qt.ShiftModifier }) // lint-ok: key names of a sequence, not shown
    // Shift is compared when a sequence names it or its key is a letter or Space ("1" is the same key with Shift on a French layout).
    readonly property int _compared: Qt.ControlModifier | Qt.AltModifier | Qt.MetaModifier

    // The `{key, modifiers}` of a `sequence`.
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
        return { key: key, modifiers: modifiers }
    }

    // The caps of a `sequence`, as the status line and the menus write them.
    function caps(sequence: string): string {
        const words = { "Ctrl": KeyLabels.ctrl, "Alt": KeyLabels.alt, "Esc": KeyLabels.esc, "Del": KeyLabels.del, "Return": KeyLabels.enter, "Enter": KeyLabels.enter, "Space": KeyLabels.space } // lint-ok: key names, not shown
        return sequence.split("+").map(part => words[part] ?? part).join(" ")
    }

    function _on(entry: var): bool {
        return entry.enabled !== false
    }

    function _told(entry: var): bool {
        return (entry.shown ?? root._on(entry)) !== false
    }

    // The action named `id`: this kit's, else the window's.
    function find(id: string): var {
        return root.actions.find(entry => entry.id === id) ?? root.inherit?.find(id)
    }

    // The hints of the set in force: `{keys, label}` each, none for an action that is off.
    readonly property var hints: {
        const hints = []
        for (const item of root.sets[root.set] ?? []) {
            if (typeof item === "string") {
                const entry = root.find(item)
                if (entry && root._told(entry) && entry.label)
                    hints.push({ keys: [root.caps(entry.key)], label: entry.label })
            } else if (item.ids) {
                const entries = item.ids.map(id => root.find(id))
                if (entries.every(entry => entry && root._told(entry)))
                    hints.push({ keys: entries.map(entry => root.caps(entry.key)), label: item.label })
            } else {
                hints.push({ keys: item.keys, label: item.label })
            }
        }
        return hints
    }

    // What is wrong in the declaration (empty when sound): a set naming no action, a list entry
    // saying nobody handles it, a key shown by no set.
    readonly property var problems: {
        const found = []
        const told = new Set()
        for (const name of Object.keys(root.sets)) {
            for (const item of root.sets[name]) {
                if (typeof item === "string" || item.ids) {
                    for (const id of typeof item === "string" ? [item] : item.ids) {
                        if (!root.find(id))
                            found.push(name + ": no action " + id) // lint-ok: message for tests, not shown
                        else
                            told.add(id)
                    }
                } else if (!item.by) {
                    found.push(name + ": '" + item.label + "' says no list handles it") // lint-ok: message for tests, not shown
                }
            }
        }
        for (const entry of root.actions) {
            if (!entry.key || typeof entry.run !== "function")
                found.push((entry.id ?? "?") + ": no key or nothing to run") // lint-ok: message for tests, not shown
            else if (root.parse(entry.key).key === 0)
                found.push(entry.id + ": its key " + entry.key + " is not a key") // lint-ok: message for tests, not shown
            else if (!entry.silent && !told.has(entry.id))
                found.push(entry.id + ": its key " + entry.key + " is in no hint") // lint-ok: message for tests, not shown
        }
        return found
    }

    // Run the first action that `event` is the key of (those naming Shift first); false when none is on.
    // An action naming Shift that is off still takes its key (unless another that is on has it), so it does
    // not fall to the same key without Shift.
    function handle(event: var): bool {
        if (!root.enabled)
            return false
        // Enter on the keypad is the same key as Return.
        const pressed = event.key === Qt.Key_Enter ? Qt.Key_Return : event.key
        // The keys that name Shift first: "A" is not "Shift+A", and the first would take both.
        for (const shifted of [true, false]) {
            let absorbed = false
            for (const entry of root.actions) {
                if (entry.global || !entry.key || (!shifted && !root._on(entry)))
                    continue
                const want = root.parse(entry.key)
                if (!!(want.modifiers & Qt.ShiftModifier) !== shifted)
                    continue
                // A letter or Space with Shift on is another key ("D" is not "Shift+D"); a digit or a sign is not.
                const letter = (want.key >= Qt.Key_A && want.key <= Qt.Key_Z) || want.key === Qt.Key_Space
                const compared = root._compared | (shifted || letter ? Qt.ShiftModifier : 0)
                if (pressed !== want.key || (event.modifiers & compared) !== want.modifiers)
                    continue
                if (!root._on(entry)) {
                    absorbed = true
                    continue
                }
                if (event.isAutoRepeat && !entry.repeat)
                    return true
                entry.run()
                return true
            }
            if (absorbed)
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
