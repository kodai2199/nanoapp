pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Layouts
import NanoApp.Theme
import NanoApp.Controls
import NanoApp.Bridge

// One role of the bench: its channel, its safety limits, what it reads and what it is set to. `entry` is the
// role as the bridge says it; the card shows it and passes what is typed back, and decides nothing.
// Typed text never comes from a binding: a refresh of the readings must not touch it.
AppChannelCard {
    id: root
    objectName: "channelCard"

    required property var entry
    // The choices of the box, rebuilt only when they differ so a refresh never closes an open list.
    property var choices: []
    readonly property alias choice: choice
    readonly property alias setField: setField
    readonly property alias setButton: setButton
    readonly property alias warnButton: warnButton
    readonly property BenchLimitField firstLimit: limitRow.count > 0 ? limitRow.itemAt(0) as BenchLimitField : null
    // The role asks to be set without limits (the screen opens its warning).
    signal warnRequested(string role)
    // Up from the first control: the screen moves the focus to the instruments.
    signal leaveUp

    // The controls that take the focus, in Tab order.
    function stops(): var {
        const found = [choice.field]
        for (let i = 0; i < limitRow.count; i++)
            found.push((limitRow.itemAt(i) as BenchLimitField).field)
        found.push(warnButton, setField.field, setButton)
        return found
    }

    function limitAt(index: int): var {
        return root.entry.limits[index]
    }

    function apply(): void {
        setField.applied = setField.text
        Bench.setValue(root.entry.name, setField.text)
    }

    function syncChoices(): void {
        const next = [{ value: "", text: qsTr("None") }]
        for (const item of root.entry.choices)
            next.push({ value: item.value, text: BenchWords.choiceText(item, root.entry.name),
                          taken: item.takenBy !== "" && item.takenBy !== root.entry.name })
        if (JSON.stringify(next) !== JSON.stringify(root.choices))
            root.choices = next
    }

    onEntryChanged: syncChoices()
    Component.onCompleted: syncChoices()

    title: entry.name
    subtitle: BenchWords.subtitle(entry)
    tag: BenchWords.limitsTag(entry)
    tagTone: BenchWords.limitsTone(entry)

    AppLabel {
        objectName: "missingLine"
        visible: root.entry.missingCode !== ""
        text: BenchWords.missingText(root.entry)
        color: Theme.warning
        wrap: true
        Layout.fillWidth: true
        Layout.minimumWidth: 0
    }
    AppComboBox {
        id: choice
        objectName: "channelChoice"
        field.objectName: "channelChoiceBox"
        label: ""
        model: root.choices
        currentValue: root.entry.channel
        upLeaves: true
        Accessible.name: qsTr("Channel of %1").arg(root.entry.name)
        onLeaveUp: root.leaveUp()
        // A step with the arrow keys onto a channel another role holds goes on to the next free one.
        onActivated: value => {
            const from = root.choices.findIndex(item => item.value === root.entry.channel)
            let at = root.choices.findIndex(item => item.value === value)
            const step = at > from ? 1 : -1
            while (at >= 0 && at < root.choices.length && root.choices[at].taken)
                at += step
            if (at < 0 || at >= root.choices.length || root.choices[at].value === root.entry.channel)
                choice.currentValue = root.entry.channel
            else
                Bench.bind(root.entry.name, root.choices[at].value)
        }
        Layout.fillWidth: true
    }
    RowLayout {
        spacing: Theme.space2
        Layout.fillWidth: true

        Repeater {
            id: limitRow
            model: root.entry.limits.length

            BenchLimitField {
                required property int index
                objectName: "limitField"
                // A third each, whatever the label; a label that does not fit elides.
                Layout.preferredWidth: 1
                Layout.minimumWidth: 0
                role: root.entry.name
                limit: root.limitAt(index).name
                label: BenchWords.limitLabel(root.limitAt(index).name)
                unit: root.limitAt(index).unit
                saved: root.limitAt(index).text
                code: root.limitAt(index).error
                detail: root.limitAt(index).error !== "" ? Bench.errorDetail(root.entry.name, root.limitAt(index).name) : ""
                warn: root.limitAt(index).text === "" && !root.entry.accepted
            }
        }
    }
    AppButton {
        id: warnButton
        objectName: "warnButton"
        visible: root.entry.missingCode === "" && !root.entry.accepted
            && (root.entry.limitsState === "none" || root.entry.limitsState === "incomplete")
        text: qsTr("Work without limits…")
        tone: "warning"
        small: true
        Layout.fillWidth: false
        onClicked: root.warnRequested(root.entry.name)
    }
    Item {
        Layout.fillHeight: true
        Layout.topMargin: -Theme.space3
    }
    Rectangle {
        color: Theme.divider
        Layout.fillWidth: true
        Layout.preferredHeight: Theme.borderWidth
    }
    RowLayout {
        spacing: Theme.space3
        Layout.fillWidth: true

        ColumnLayout {
            spacing: Theme.space2
            Layout.fillWidth: true
            Layout.minimumWidth: 0
            Layout.alignment: Qt.AlignTop

            RowLayout {
                objectName: "readings"
                spacing: Theme.space3
                Layout.fillWidth: true
                Layout.minimumWidth: 0

                Repeater {
                    model: Math.max(2, root.entry.readings.length)

                    AppReading {
                        id: reading
                        required property int index
                        readonly property var shown: reading.index < root.entry.readings.length ? root.entry.readings[reading.index] : undefined
                        value: reading.shown ? reading.shown.value : "–"
                        unit: reading.shown && reading.shown.value !== "–" ? reading.shown.unit : ""
                        muted: !reading.shown || reading.shown.value === "–"
                    }
                }
                Item {
                    Layout.fillWidth: true
                }
            }
            AppStateDot {
                objectName: "liveLine"
                quiet: true
                status: root.entry.walking ? "busy" : root.live ? "ok" : "idle"
                text: root.entry.walking ? qsTr("going to %1 %2").arg(root.entry.walkTarget).arg(root.entry.output.unit)
                    : root.nonZero ? qsTr("set to %1 %2").arg(root.entry.output.value).arg(root.entry.output.unit)
                    : root.live ? qsTr("live · %1").arg(root.entry.readAt) : qsTr("not connected")
                Layout.fillWidth: true
            }
        }
        RowLayout {
            spacing: Theme.space2
            Layout.alignment: Qt.AlignTop

            AppNumberField {
                id: setField
                objectName: "setField"
                compact: true
                placeholderText: qsTr("Set to")
                unit: root.entry.output.unit
                errorText: BenchWords.fieldError(root.entry.setError, root.entry.setError !== "" ? Bench.errorDetail(root.entry.name, "") : "")
                enabled: root.entry.canSet
                // What was last applied: Esc brings it back.
                property string applied: ""
                property string saved: root.entry.setText
                Accessible.description: root.entry.canSet ? "" : root.entry.cannotSetWhy
                onSavedChanged: if (saved !== "" && text !== saved) text = saved
                onAccepted: root.apply()
                Keys.onEscapePressed: event => {
                    event.accepted = text !== applied
                    if (event.accepted)
                        text = applied
                }
                HoverHandler {
                    id: setHover
                }
                AppToolTip {
                    text: root.entry.cannotSetWhy
                    visible: setHover.hovered && !root.entry.canSet && root.entry.cannotSetWhy !== ""
                }
            }
            AppButton {
                id: setButton
                objectName: "setButton"
                text: root.entry.walking ? qsTr("Stop") : qsTr("Set")
                small: true
                enabled: root.entry.walking || root.entry.canSet
                Layout.fillWidth: false
                Layout.alignment: Qt.AlignTop
                Layout.topMargin: Theme.space1 / 2
                Accessible.description: root.entry.canSet || root.entry.walking ? "" : root.entry.cannotSetWhy
                onClicked: root.entry.walking ? Bench.stop(root.entry.name) : root.apply()
            }
        }
    }

    // Live: the channel is connected and read.
    readonly property bool live: entry.readAt !== ""
    readonly property bool nonZero: entry.output.value !== "–" && parseFloat(entry.output.value) !== 0
}
