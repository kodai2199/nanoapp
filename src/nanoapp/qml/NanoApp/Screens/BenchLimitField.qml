import QtQuick
import NanoApp.Controls
import NanoApp.Bridge

// A safety limit as a field. `saved` is the text the bridge holds; the field takes it only when it changes,
// never as a binding, so what is being typed survives a refresh. Leaving the field or Enter hands the text to
// the bridge. Esc brings back the last good text.
AppNumberField {
    id: root

    property string role
    property string limit
    property string saved
    property string code
    property string detail
    // The last text the core accepted.
    property string good

    placeholderText: "–"
    description: BenchWords.limitDescription(limit)
    errorText: BenchWords.fieldError(code, detail)
    onSavedChanged: {
        if (code === "")
            good = saved
        if (text !== saved)
            text = saved
    }
    onCodeChanged: if (code === "") good = saved
    Component.onCompleted: {
        good = saved
        text = saved
    }
    onAccepted: send()
    onEdited: send()
    Keys.onEscapePressed: event => {
        event.accepted = text !== good || code !== ""
        if (!event.accepted)
            return
        text = good
        if (code !== "")
            Bench.setLimit(role, limit, good)
    }

    function send(): void {
        if (text !== saved || code !== "")
            Bench.setLimit(role, limit, text)
    }
}
