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
    // A run has the instruments: what the core would refuse "in-run" waits for its end. The
    // readings stay live.
    property bool locked: false
    // The choices of the box, rebuilt only when they differ so a refresh never closes an open list.
    property var choices: []
    readonly property alias choice: choice
    // The channel box's list is open.
    readonly property bool choosing: choice.field.popup.visible
    readonly property alias setField: setField
    readonly property alias setButton: setButton
    readonly property alias warnButton: warnButton
    readonly property alias missingLine: missingLine
    readonly property alias kindLine: kindLine
    readonly property alias memberChannel: memberChannel
    readonly property alias removeChannel: removeChannel
    readonly property Item limits: limitRow
    readonly property alias confirmLimits: confirmLimits
    readonly property alias limitsCaption: limitsCaption
    readonly property alias liveLine: liveLine
    readonly property Item readings: readingList
    readonly property BenchLimitField firstLimit: limitRow.count > 0 ? limitRow.itemAt(0) as BenchLimitField : null
    // The channel has nothing to set (a lock-in's reading): its readings are named and scaled, and there is no Set row.
    // A limit typed and not yet handed to the bench: the Confirm limits button shows.
    readonly property bool limitsPending: {
        for (let i = 0; i < limitRow.count; i++) {
            if ((limitRow.itemAt(i) as BenchLimitField)?.pending)
                return true
        }
        return false
    }
    readonly property bool readOnly: entry.cannotSetWhy === "no-setting"
    // The role asks to be set without limits (the screen opens its warning).
    signal warnRequested(string role)
    // a channel of a list role is at its place `index`; Alt+Up and Alt+Down moved it to `to`.
    signal moved(string role, int to)
    // × asked to take this channel out of its list role.
    signal removed(string role)
    // one channel of a list role: its channel is shown, not chosen, and it has × and a place.
    readonly property bool member: entry.index >= 0
    // the empty list itself, with no channel yet: the list's own block shows it, not a card.
    readonly property bool placeholder: entry.index < 0 && Bench.lists[entry.name] !== undefined

    function move(delta: int): void {
        const to = root.entry.index + delta
        const block = Bench.lists[root.entry.role]
        if (!root.member || root.locked || !block || to < 0 || to >= block.count)
            return
        root.moved(root.entry.role, to)
        Bench.moveChannel(root.entry.role, root.entry.index, to)
    }

    visible: !placeholder
    Keys.onPressed: event => {
        if (root.member && (event.modifiers & Qt.AltModifier) && (event.key === Qt.Key_Up || event.key === Qt.Key_Down)) {
            root.move(event.key === Qt.Key_Up ? -1 : 1)
            event.accepted = true
        }
    }

    // The controls that take the focus, in Tab order.
    function stops(): var {
        const found = [choice.field]
        for (let i = 0; i < limitRow.count; i++)
            found.push((limitRow.itemAt(i) as BenchLimitField).field)
        found.push(warnButton, setField.field, setButton)
        return found
    }

    // First control of a list channel (its channel is not a box): the limits, else Set to.
    function focusFirst(): void {
        const first = root.firstLimit ? root.firstLimit.field : setField.field
        first.forceActiveFocus(Qt.TabFocusReason)
    }

    function limitAt(index: int): var {
        // A field outlives its limit for a moment when the role changes: it reads blank, never undefined.
        return root.entry.limits[index] ?? BenchWords.blankLimit
    }

    // Set to: nothing typed, nothing asked. Once the walk has started the field is empty (the quiet line says
    // where the channel goes); a refusal keeps the text, with the reason under it.
    function apply(): void {
        if (setField.text.trim() === "")
            return
        Bench.setValue(root.entry.name, setField.text)
        if (root.entry.setError === "")
            emptySet()
    }

    function emptySet(): void {
        setField.text = ""
        setField.before = ""
    }

    // Stop (button or Esc): the channel goes back to zero, and the field is empty.
    function stopWalk(): void {
        Bench.stop(root.entry.name)
        emptySet()
    }

    function syncChoices(): void {
        const next = [{ value: "", text: qsTr("None") }]
        for (const item of root.entry.choices)
            next.push({ value: item.value, text: BenchWords.choiceText(item, root.entry.name, Bench.roles), lead: item.instrument,
                          taken: item.takenBy !== "" && item.takenBy !== root.entry.name })
        if (JSON.stringify(next) !== JSON.stringify(root.choices))
            root.choices = next
    }

    onEntryChanged: syncChoices()

    // The words of the choices are assigned, not bound: a new language words them again.
    Connections {
        target: Language
        function onLanguageChanged() { root.syncChoices() }
    }
    // All outputs 0 V: every field is empty.
    Connections {
        target: Bench
        function onDone(action) { if (action === "zero") root.emptySet() }
    }
    Component.onCompleted: syncChoices()

    title: BenchWords.roleName(entry)
    subtitle: BenchWords.subtitle(entry)
    tag: BenchWords.limitsTag(entry)
    tagTone: BenchWords.limitsTone(entry)
    badge: BenchWords.inRunTag(root.locked)
    badgeName: "inRunLine" // lint-ok: an object name, not shown

    AppLabel {
        id: missingLine
        objectName: "missingLine"
        visible: root.entry.missingCode !== ""
        text: BenchWords.missingText(root.entry)
        color: Theme.warning
        wrap: true
        Layout.fillWidth: true
        Layout.minimumWidth: 0
    }
    AppLabel {
        id: kindLine
        objectName: "kindLine"
        text: root.entry.kindLabel
        // The title says it already for a role named after its kind.
        visible: text !== "" && text !== root.title
        role: "detail"
        Layout.fillWidth: true
    }
    RowLayout {
        objectName: "memberLine"
        visible: root.member
        spacing: Theme.space2
        Layout.fillWidth: true

        AppLabel {
            id: memberChannel
            objectName: "memberChannel"
            text: BenchWords.channelName(root.entry.channel)
            role: "strong"
            Layout.fillWidth: true
            Layout.minimumWidth: 0
        }
        AppIconButton {
            id: removeChannel
            objectName: "removeChannel"
            iconName: "x"
            label: qsTr("Take %1 off").arg(BenchWords.roleName(root.entry))
            enabled: !root.locked
            onClicked: {
                root.removed(root.entry.role)
                Bench.removeChannel(root.entry.role, root.entry.index)
            }
        }
    }
    AppComboBox {
        id: choice
        visible: !root.member
        objectName: "channelChoice"
        field.objectName: "channelChoiceBox"
        label: qsTr("Channel")
        model: root.choices
        currentValue: root.entry.channel
        enabled: !root.locked
        arrowsOpen: true
        Accessible.name: qsTr("Channel of %1").arg(BenchWords.roleName(root.entry))
        // A step with the arrow keys onto a channel another role holds goes on to the next free one.
        onActivated: value => {
            const from = root.choices.findIndex(item => item.value === root.entry.channel)
            let at = root.choices.findIndex(item => item.value === value)
            const step = at > from ? 1 : -1
            while (at >= 0 && at < root.choices.length && root.choices[at].taken)
                at += step
            // No free channel that way, or the same one: nothing is bound; the box goes back to the bench's channel by itself.
            if (at >= 0 && at < root.choices.length && root.choices[at].value !== root.entry.channel)
                Bench.bind(root.entry.name, root.choices[at].value)
        }
        Layout.fillWidth: true
    }
    RowLayout {
        spacing: Theme.space2
        Layout.fillWidth: true

        Repeater {
            id: limitRow
            model: root ? root.entry.limits.length : 0

            BenchLimitField {
                id: field
                required property int index
                // `root` is null while the card is torn down and the delegate is still told to update: the
                // delegate reads the card once here, and every binding below reads this.
                readonly property var shown: root ? root.limitAt(index) : BenchWords.blankLimit
                readonly property var owner: root ? root.entry : null
                objectName: "limitField"
                enabled: !root.locked
                // A third each, whatever the label; a label that does not fit elides.
                Layout.preferredWidth: 1
                Layout.minimumWidth: 0
                role: field.owner ? field.owner.name : ""
                limit: field.shown.name
                label: BenchWords.limitLabel(field.shown.name, field.shown.label)
                unit: field.shown.unit
                saved: field.shown.text
                good: field.shown.good
                fromFile: field.shown.fromFile
                code: field.shown.error
                detail: field.shown.error !== "" && field.owner ? Bench.errorDetail(field.owner.name, field.shown.name) : ""
                warn: field.shown.text === "" && !!field.owner && !field.owner.accepted
            }
        }
    }
    AppButton {
        id: confirmLimits
        objectName: "confirmLimits"
        // Leaving a field or Enter confirms it too; the button says so to a mouse. It takes no focus, so the
        // field keeps it and is sent once, by the click.
        focusPolicy: Qt.NoFocus
        visible: root.limitsPending
        enabled: !root.locked
        text: qsTr("Confirm limits")
        variant: "accent"
        small: true
        Layout.fillWidth: false
        onClicked: {
            for (let i = 0; i < limitRow.count; i++)
                (limitRow.itemAt(i) as BenchLimitField).send()
        }
    }
    AppLabel {
        id: limitsCaption
        objectName: "limitsCaption"
        visible: root.entry.limits.length > 0 && root.entry.limitsState !== "not-needed"
        text: qsTr("Safety limits: NanoApp refuses an experiment that asks for more.")
        role: "detail"
        wrap: true
        Layout.fillWidth: true
    }
    AppButton {
        id: warnButton
        objectName: "warnButton"
        enabled: !root.locked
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
    GridLayout {
        id: lower

        // The readings never elide: when they and the "Set to" controls do not fit on one row, the controls
        // go to a second row under them.
        readonly property bool sideBySide: controls.visible && readingsRow.implicitWidth + controls.implicitWidth + columnSpacing <= width

        columns: sideBySide ? 2 : 1
        columnSpacing: Theme.space3
        rowSpacing: Theme.space2
        Layout.fillWidth: true

        ColumnLayout {
            spacing: Theme.space2
            Layout.fillWidth: true
            Layout.minimumWidth: 0
            Layout.alignment: Qt.AlignTop

            RowLayout {
                id: readingsRow
                objectName: "readings"
                spacing: Theme.space3
                Layout.fillWidth: true
                Layout.minimumWidth: 0

                Repeater {
                    id: readingList
                    model: root.readOnly ? root.entry.readingsSi.length : Math.max(2, root.entry.readings.length)

                    AppReading {
                        id: reading
                        objectName: "reading"
                        required property int index
                        readonly property var shown: reading.index < root.entry.readings.length ? root.entry.readings[reading.index] : undefined
                        // Named and scaled as the instrument's rows do when there is no setting to tell set from measured.
                        readonly property var named: root.readOnly ? root.entry.readingsSi[reading.index] : undefined
                        label: reading.named ? BenchWords.fieldName(reading.named) : BenchWords.readingLabel(reading.shown, reading.index)
                        value: reading.named ? reading.named.value : reading.shown ? reading.shown.value : "–"
                        unit: reading.named ? reading.named.unit : reading.shown && reading.shown.value !== "–" ? reading.shown.unit : ""
                        muted: !(reading.named ?? reading.shown) || (reading.named ?? reading.shown).value === "–"
                    }
                }
                Item {
                    Layout.fillWidth: true
                }
            }
            AppStateDot {
                id: liveLine
                objectName: "liveLine"
                quiet: true
                status: root.entry.walking ? "busy" : root.live ? "ok" : "idle"
                text: root.entry.walking ? (qsTr("going to %1 %2").arg(root.entry.walkTarget).arg(root.entry.output.unit)
                        + (root.entry.walkRemaining > 0 ? " · " + BenchWords.estimate(root.entry.walkRemaining) : ""))
                    : root.entry.kept ? BenchWords.keptText(root.entry.kept)
                : root.entry.away ? qsTr("set to %1 %2").arg(root.entry.output.value).arg(root.entry.output.unit)
                    : root.live ? qsTr("live · %1").arg(root.entry.readAt) : qsTr("not connected")
                Layout.fillWidth: true
            }
        }
        RowLayout {
            id: controls
            visible: !root.readOnly
            spacing: Theme.space2
            Layout.alignment: Qt.AlignTop

            AppNumberField {
                id: setField
                objectName: "setField"
                compact: true
                // A little narrower than the usual compact field: the Italian "Imposta" button must leave the readings their room.
                Layout.preferredWidth: Theme.compactFieldWidth - Theme.space3
                placeholderText: qsTr("Set to")
                unit: root.entry.output.unit
                errorText: BenchWords.fieldError(root.entry.setError, root.entry.setError !== "" ? Bench.errorDetail(root.entry.name, "") : "")
                enabled: root.entry.canSet && !root.locked
                // The text when the edit started (focus came, or the last value went through): Esc brings it back.
                property string before: ""
                property string saved: root.entry.setText
                Accessible.description: root.entry.canSet ? "" : BenchWords.cannotSet(root.entry)
                onSavedChanged: if (saved !== "" && text !== saved) text = saved
                onAccepted: root.apply()
                field.onActiveFocusChanged: if (field.activeFocus) before = text
                Keys.onEscapePressed: event => {
                    const refused = root.entry.setError !== ""
                    event.accepted = text !== before || refused
                    if (!event.accepted)
                        return
                    text = before
                    if (refused)
                        Bench.discardSet(root.entry.name)
                }
                HoverHandler {
                    id: setHover
                }
                AppToolTip {
                    text: BenchWords.cannotSet(root.entry)
                    visible: setHover.hovered && !root.entry.canSet && root.entry.cannotSetWhy !== ""
                }
            }
            AppButton {
                id: setButton
                objectName: "setButton"
                text: root.entry.walking ? qsTr("Stop") : qsTr("Set")
                small: true
                enabled: (root.entry.walking || root.entry.canSet) && !root.locked
                Layout.fillWidth: false
                Layout.alignment: Qt.AlignTop
                Layout.topMargin: Theme.space1 / 2
                Accessible.description: root.entry.canSet || root.entry.walking ? "" : BenchWords.cannotSet(root.entry)
                onClicked: root.entry.walking ? root.stopWalk() : root.apply()
            }
        }
    }

    // Live: the channel is connected and read.
    readonly property bool live: entry.readAt !== ""
}
