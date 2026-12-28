import QtQuick
import NanoApp.Controls
import NanoApp.Bridge

// "Wired to": the lab's own word for what a channel is connected to. Type it, or pick a suggestion (the roles
// experiments name, the labels already used). Enter, a pick or leaving the box hands it to the instruments; empty
// clears it and the channel goes by its own name. `saved` is the text the bridge holds, taken only when it
// changes, so what is being typed survives a refresh.
AppSuggestBox {
    id: root

    required property string instrument
    required property string channel
    property string saved

    objectName: "wiredBox"
    label: qsTr("Wired to")
    description: qsTr("Your own word for what this channel is connected to. Experiments offer the channel by it.")
    placeholderText: root.channel
    suggestions: Instruments.suggestions
    onSavedChanged: {
        if (text !== saved)
            text = saved
    }
    Component.onCompleted: text = saved
    onAccepted: send()
    onEdited: send()

    function send(): void {
        if (text !== saved)
            root.refused = !Instruments.setChannelLabel(instrument, channel, text.trim())
    }
}
