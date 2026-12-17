pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Layouts
import NanoApp.Theme
import NanoApp.Controls
import NanoApp.Bridge

// The channels of one instrument, rows inside its card. Each row has the channel's name, the kinds it plays (as
// the driver words them), what a run left it at with Zero, and under them its fields: Wired to and the limits
// its kinds declare. It shows what `Instruments` says and hands typed text on; the fields keep what is typed.
ColumnLayout {
    id: root

    required property var instrument
    // The instruments are on loan to a run: the fields and Zero are off.
    property bool locked: false
    readonly property Item lines: rowRepeater
    // The fields of a row sit as many to a line as fit (never narrower than this).
    readonly property int fieldMin: Theme.cardMinWidth * 3 / 5
    readonly property int perLine: Math.max(1, Math.floor((width + Theme.space3) / (fieldMin + Theme.space3)))

    // Every control of every row, in Tab order.
    function stops(): var {
        let found = []
        const call = "stops" // lint-ok: a member name, not text
        for (let i = 0; i < rowRepeater.count; i++) {
            const line = rowRepeater.itemAt(i)
            if (line)
                found = found.concat(line[call]())
        }
        return found
    }

    // Enter, Space and Delete the fields leave unused do not reach the card around them (they would open its menu).
    Keys.onPressed: event => {
        if ([Qt.Key_Return, Qt.Key_Enter, Qt.Key_Space, Qt.Key_Delete, Qt.Key_Menu].includes(event.key))
            event.accepted = true
    }

    spacing: 0

    Repeater {
        id: rowRepeater

        // A count, not the array: a new view keeps the rows (and what is typed in them).
        model: root.instrument.channelKinds.length

        ColumnLayout {
            id: line

            readonly property alias nameLabel: channelId
            readonly property alias kindsLabel: kinds
            readonly property alias readingLabel: reading
            readonly property alias nowLabel: now
            readonly property alias zeroKept: zeroKept
            readonly property alias wired: wired
            readonly property alias confirm: confirm
            readonly property alias limitFields: limits
            readonly property alias switchRows: options
        readonly property alias setRow: setRow
            required property int index
            // `root` is null while the holder is torn down and a delegate is still told to update.
            readonly property var channel: root ? (root.instrument.channelKinds[index] ?? InstrumentsWords.blankChannel) : InstrumentsWords.blankChannel
            readonly property string value: root.instrument.name + ":" + channel.name
            readonly property var kept: Instruments.kept.find(item => item.instrument === root.instrument.name && item.channel === channel.name) ?? null
            readonly property bool holdsKept: !!line.kept
        // What the instruments hold of it while it is away from zero or on its way there.
        readonly property var held: Instruments.held.find(item => item.channel === line.value) ?? null

            function stops(): var {
                return [wired.field].concat(limits.stops(), setRow.visible ? [setRow.setField.field, setRow.setButton] : [])
            }

            spacing: Theme.space2
            Layout.fillWidth: true
            Layout.topMargin: Theme.space2
            Layout.bottomMargin: Theme.space2

            Rectangle {
                visible: line.index > 0
                color: Theme.divider
                opacity: 0.6
                Layout.fillWidth: true
                Layout.preferredHeight: Theme.borderWidth
                Layout.bottomMargin: Theme.space1
            }
            RowLayout {
                spacing: Theme.space4
                Layout.fillWidth: true
                Layout.minimumHeight: Theme.controlHeightSmall

                AppLabel {
                    id: channelId

                    text: qsTr("Channel %1").arg(line.channel.name)
                    role: "strong"
                    Layout.alignment: Qt.AlignVCenter
                }
                AppLabel {
                    id: kinds

                    objectName: "channelKinds"
                    text: InstrumentsWords.kindsText(line.channel)
                    role: "detail"
                    Layout.fillWidth: true
                    Layout.minimumWidth: 0
                    Layout.alignment: Qt.AlignVCenter
                }
                // What the channel reads now ("now 0.000 V"), at the end of its row.
                AppLabel {
                    id: now

                    objectName: "channelNow"
                    visible: text !== ""
                    text: root.instrument.state === "connected" ? InstrumentsWords.nowText(Instruments.readings[line.value]) : ""
                    role: "detail"
                    font.features: Theme.tabularDigits
                    horizontalAlignment: Text.AlignRight
                    Layout.alignment: Qt.AlignVCenter
                }
                AppLabel {
                    id: reading

                    visible: !!line.kept
                    text: line.kept ? InstrumentsWords.keptText(line.kept) : ""
                    color: Theme.warning
                    horizontalAlignment: Text.AlignRight
                    Layout.alignment: Qt.AlignVCenter
                }
                AppButton {
                    id: zeroKept

                    visible: !!line.kept
                    text: qsTr("Zero")
                    small: true
                    enabled: !root.locked && !Instruments.zeroing
                    Accessible.name: qsTr("Zero %1").arg(line.value)
                    Layout.alignment: Qt.AlignVCenter
                    onClicked: Instruments.stop(line.kept.role)
                }
                InstrumentsConfirmLimits {
                    id: confirm

                    fields: limits
                    locked: root.locked
                    Layout.alignment: Qt.AlignVCenter
                }
            }
            GridLayout {
                columns: root.perLine
                columnSpacing: Theme.space3
                rowSpacing: Theme.space2
                uniformCellWidths: true
                Layout.fillWidth: true

                InstrumentsWiredBox {
                    id: wired

                    instrument: root.instrument.name
                    channel: line.channel.name
                    saved: line.channel.wiredTo
                    enabled: !root.locked
                    Layout.minimumWidth: 0
                }
                InstrumentsLimitFields {
                    id: limits

                    instrument: root.instrument.name
                    entry: line.channel
                    locked: root.locked
                }
            }

            // A driver's on/off options for this channel, each with its help under it.
            Repeater {
                id: options
                model: line.channel.switches
                ColumnLayout {
                    id: option
                    required property var modelData
                    readonly property alias toggle: toggle
                    readonly property alias note: note
                    spacing: 0
                    Layout.fillWidth: true
                    AppSwitch {
                        id: toggle
                        label: option.modelData.label
                        checked: option.modelData.on
                        enabled: !root.locked
                        onToggled: Instruments.setChannelSwitch(root.instrument.name, line.channel.name, option.modelData.name, checked)
                    }
                    AppLabel {
                        id: note
                        visible: text !== ""
                        text: option.modelData.help
                        role: "detail"
                        wrapMode: Text.WordWrap
                        Layout.fillWidth: true
                    }
                }
            }

            InstrumentsSetRow {
                id: setRow

                visible: line.channel.settable
                channel: line.value
                entry: line.channel
                held: line.held
                locked: root.locked
            }
        }
    }
}
