import QtQuick
import NanoApp.Controls
import NanoApp.Bridge

// A safety limit as a field. `saved` is the text the bridge holds; the field takes it only when it changes,
// never as a binding, so what is being typed survives a refresh. Leaving the field or Enter hands the text to
// the bridge (and so does the card's Confirm limits button, shown while `pending`). Esc brings back the last good
// text.
AppNumberField {
    id: root

    property string role
    property string limit
    property string saved
    property string code
    property string detail
    // What the core holds, which Esc brings back (the bridge says it: a refused text is not it).
    property string good
    // The error belongs to a value the file holds, not to what was typed: Esc has nothing to undo.
    property bool fromFile: false
    // Typed and not yet handed to the bridge.
    readonly property bool pending: text !== saved

    placeholderText: "–"
    description: BenchWords.limitDescription(limit)
    errorText: BenchWords.fieldError(code, detail)
    onSavedChanged: {
        if (text !== saved)
            text = saved
    }
    Component.onCompleted: text = saved
    onAccepted: send()
    onEdited: send()
    Keys.onEscapePressed: event => {
        const refused = code !== "" && !fromFile
        event.accepted = text !== good || refused
        if (!event.accepted)
            return
        text = good
        if (refused)
            Bench.discardLimit(role, limit)
    }

    function send(): void {
        if (text !== saved || code !== "")
            Bench.setLimit(role, limit, text)
    }
}
