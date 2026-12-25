import QtQuick
import QtQuick.Layouts
import NanoApp.Theme
import NanoApp.Controls
import NanoApp.Bridge

// Sets one output channel by hand: "Set to [value] V" and Set, which is Stop while the channel
// goes there (under its own largest jump and wait between steps), and where it is going. A
// refusal (beyond the limit, not a number...) is said under the field; Esc brings back the text
// from before and clears it. Off during a run and while the instrument is not connected.
RowLayout {
    id: root

    // The channel, "smu1:a", the entry `Instruments` gives it (`setUnit`, `setText`, `setError`,
    // `cannotSet`) and what the instruments hold of it (`walking`, `output`...; null: nothing).
    required property string channel
    required property var entry
    property var held: null
    property bool locked: false
    readonly property alias setField: setField
    readonly property alias setButton: setButton
    readonly property alias setNote: going
    readonly property bool walking: !!root.held && root.held.walking
    readonly property bool canSet: !root.locked && !Messages.has(root.entry.cannotSet)
    // Why the controls are off ("" when on).
    readonly property string why: Messages.has(root.entry.cannotSet) ? Messages.said(root.entry.cannotSet) : root.locked ? qsTr("A run is going: wait for it to end.") : ""

    function apply(): void {
        if (setField.text.trim() === "") {
            // Nothing typed yet: Set takes you to the field.
            setField.field.forceActiveFocus()
            return
        }
        Instruments.setValue(root.channel, setField.text)
        if (!Messages.has(root.entry.setError))
            emptySet()
    }

    function emptySet(): void {
        setField.text = ""
        setField.before = ""
    }

    spacing: Theme.space2

    // All outputs to 0 V: the field is empty.
    Connections {
        target: Instruments

        function onDone(action) {
            if (action === "zero")
                root.emptySet()
        }
    }

    AppNumberField {
        id: setField

        objectName: "setField"
        compact: true
        // A little narrower than a compact field: the Italian "Imposta" button must fit beside it.
        Layout.preferredWidth: Theme.compactFieldWidth - Theme.space3
        placeholderText: qsTr("Set to")
        unit: root.entry.setUnit
        errorText: Messages.said(root.entry.setError)
        enabled: root.canSet
        // The text when the edit began (focus came, or the last value went through): Esc brings it back.
        property string before: ""
        property string saved: root.entry.setText
        Accessible.description: root.why
        onSavedChanged: if (saved !== "" && text !== saved) text = saved
        onAccepted: root.apply()
        field.onActiveFocusChanged: if (field.activeFocus) before = text
        Keys.onEscapePressed: event => {
            const refused = Messages.has(root.entry.setError)
            event.accepted = text !== before || refused
            if (!event.accepted)
                return
            text = before
            if (refused)
                Instruments.discardSet(root.channel)
        }

        HoverHandler {
            id: setHover
        }

        AppToolTip {
            text: root.why
            visible: setHover.hovered && root.why !== ""
        }
    }

    AppButton {
        id: setButton

        objectName: "setButton"
        text: root.walking ? qsTr("Stop") : qsTr("Set")
        small: true
        enabled: root.canSet
        Layout.alignment: Qt.AlignTop
        Layout.topMargin: Theme.space1 / 2
        Accessible.description: root.why
        // Stop takes the place of Set: the second press of a double click is not a Stop
        onClicked: {
            if (!root.walking) {
                justSet.restart()
                root.apply()
            } else if (!justSet.running) {
                Instruments.stop(root.channel)
                root.emptySet()
            }
        }
    }
    Timer {
        id: justSet
        interval: Math.min(Application.styleHints.mouseDoubleClickInterval, 500)
    }

    // Where it is going, or where it was left by hand.
    AppStateDot {
        id: going

        objectName: "setNote"
        quiet: true
        visible: text !== ""
        status: root.walking ? "busy" : "idle"
        text: root.walking ? qsTr("going to %1 %2").arg(root.held.walkTarget).arg(root.entry.setUnit)
            + (root.held.walkRemaining > 0 ? " · " + InstrumentsWords.estimate(root.held.walkRemaining) : "")
            : root.held && root.held.away ? qsTr("set to %1 %2").arg(root.held.output.value).arg(root.held.output.unit) : ""
        Layout.alignment: Qt.AlignTop
        Layout.topMargin: Theme.space2
        Layout.fillWidth: true
    }
}
