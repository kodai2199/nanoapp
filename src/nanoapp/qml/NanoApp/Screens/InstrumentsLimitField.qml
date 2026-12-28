import QtQuick
import NanoApp.Controls
import NanoApp.Bridge

// A safety limit as a field. `saved` is the text the bridge holds; the field takes it only when it changes,
// never as a binding, so what is being typed survives a refresh. Leaving the field or Enter hands the text to
// the bridge (and so does the card's Confirm limits button, shown while `pending`). Esc brings back the last good
// text.
AppNumberField {
    id: root

    // The channel it limits, "smu1:a", and the limit's name.
    property string instrument
    property string channel
    property string limit
    property string saved
    // What a run uses while nothing is typed (the kind's default, worded), shown where the dash is.
    property string preset
    // What the empty field says when the limit has no default (a map, empty: none).
    property var hint: ({})
    // The refusal the field shows, as the bridge said it (an empty map: none).
    property var error: ({})
    // What the core holds, which Esc brings back (the bridge says it: a refused text is not it).
    property string good
    // The error belongs to a value the file holds, not to what was typed: Esc has nothing to undo.
    property bool fromFile: false
    // Typed and not yet handed to the bridge.
    readonly property bool pending: text !== saved
    // What was handed to the bridge and has not been answered by a new `saved` (a click on the button and the
    // focus leaving the field both send: the bridge is told once).
    property string sentText

    placeholderText: root.preset !== "" ? root.preset : Messages.has(hint) ? Messages.said(hint) : "–"
    description: InstrumentsWords.limitDescription(limit)
    errorText: Messages.said(error)
    onSavedChanged: {
        sentText = ""
        if (text !== saved)
            text = saved
    }
    Component.onCompleted: text = saved
    onAccepted: send()
    onEdited: send()
    Keys.onEscapePressed: event => {
        const refused = Messages.has(error) && !fromFile
        event.accepted = text !== good || refused
        if (!event.accepted)
            return
        text = good
        sentText = ""
        if (refused)
            Instruments.discardLimit(instrument + ":" + channel, limit)
    }

    function send(): void {
        if (text.trim() === "")
            text = ""
        if (text !== sentText && (text !== saved || Messages.has(error))) {
            sentText = text
            const had = saved
            // the limit it had, typed another way ("30,50" for 30.5, "1000 nA"): no new `saved` comes
            root.refused = !Instruments.setChannelLimit(instrument, channel, limit, text)
            if (!root.refused && saved !== "" && saved === had) {
                text = saved
                sentText = ""
            }
        }
    }
}
