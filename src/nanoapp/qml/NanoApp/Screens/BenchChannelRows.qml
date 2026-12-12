pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Layouts
import NanoApp.Theme
import NanoApp.Controls
import NanoApp.Bridge

// The channels of one instrument, as rows inside its card: the channel, the kinds it plays (as the driver words
// them), the role using it, what it reads or holds, and Zero for a channel a run left kept. The columns line up
// across rows: each is as wide as its widest cell. It shows what `Bench` says; Zero asks the bench to walk the
// role's channel to zero.
ColumnLayout {
    id: root

    required property var instrument
    // The instruments are on loan to a run: Zero would be refused.
    property bool locked: false
    // The widest cell of each fixed column; the reading column takes what is left.
    property int widthsRevision: 0
    readonly property real idWidth: widest("idWidth") // lint-ok: a property name, not shown
    readonly property real kindsWidth: widest("kindsWidth") // lint-ok: a property name, not shown
    readonly property real roleWidth: widest("roleWidth") // lint-ok: a property name, not shown
    readonly property real actionWidth: measure.implicitWidth
    readonly property Item lines: rowRepeater

    // Rounded up: the layout gives whole pixels, and a label 0.2 px short of its text elides it.
    function widest(name: string): real {
        let found = 0
        for (let i = 0; widthsRevision >= 0 && i < rowRepeater.count; i++)
            found = Math.max(found, rowRepeater.itemAt(i)?.[name] ?? 0)
        return Math.ceil(found)
    }

    objectName: "channelRows"
    spacing: 0

    Connections {
        target: Language

        function onLanguageChanged() {
            root.widthsRevision++
        }
    }

    // The width of the action slot: a Zero button, drawn nowhere.
    AppButton {
        id: measure

        visible: false
        text: qsTr("Zero")
        small: true
    }

    Repeater {
        id: rowRepeater

        model: root.instrument.channelKinds
        onItemAdded: root.widthsRevision++

        ColumnLayout {
            id: line

            readonly property alias nameLabel: channelId
            readonly property alias kindsLabel: kinds
            readonly property alias roleLabel: roleTag
            readonly property alias readingLabel: reading
            readonly property alias readingTip: readingTip
            readonly property alias zeroKept: zeroKept
            required property var modelData
            required property int index
            readonly property string value: root.instrument.name + ":" + modelData.name
            readonly property var bound: Bench.roles.find(entry => entry.channel === line.value)
            readonly property var kept: line.bound && line.bound.kept ? line.bound.kept : null
            readonly property bool holdsKept: !!line.kept
            readonly property var parts: line.bound ? BenchWords.readingsSi(line.bound.readingsSi) : []
            // The longest start of the readings that fits the column, whole readings only, saying how many it leaves
            // out ("x 1.20 mV · y 300 µV +2"); all of them are in the tooltip.
            readonly property var prefixes: line.parts.map((item, at) => line.parts.slice(0, at + 1).join(" · ")
                + (at < line.parts.length - 1 ? " " + qsTr("+%1").arg(line.parts.length - 1 - at) : ""))
            readonly property int fitting: {
                let count = 0
                for (let i = 0; line.widthsReady && i < fits.count; i++) {
                    if ((fits.itemAt(i) as AppLabel).implicitWidth <= readingCell.width)
                        count = i + 1
                }
                return Math.max(count, line.parts.length > 0 ? 1 : 0)
            }
            readonly property bool widthsReady: fits.count === line.prefixes.length
            // What the reading cell keeps whatever the window: one whole reading (or the kept line).
            readonly property real readingFloor: line.kept ? reading.implicitWidth
                : line.widthsReady && fits.count > 0 ? (fits.itemAt(0) as AppLabel).implicitWidth : 0
            readonly property real idWidth: channelId.implicitWidth
            readonly property real kindsWidth: kinds.implicitWidth
            readonly property real roleWidth: roleTag.implicitWidth

            objectName: "channelRow"
            spacing: 0
            Layout.fillWidth: true

            Rectangle {
                visible: line.index > 0
                color: Theme.divider
                opacity: 0.6
                Layout.fillWidth: true
                Layout.preferredHeight: Theme.borderWidth
            }
            RowLayout {
                spacing: Theme.space4
                Layout.fillWidth: true
                Layout.preferredHeight: Theme.controlHeight + Theme.space1

                AppLabel {
                    id: channelId

                    objectName: "channelName"
                    text: line.modelData.name
                    role: "strong"
                    Layout.preferredWidth: root.idWidth
                    Layout.minimumWidth: root.idWidth
                    Layout.alignment: Qt.AlignVCenter
                }
                AppLabel {
                    id: kinds

                    objectName: "channelKinds"
                    text: BenchWords.kindsText(line.modelData)
                    role: "detail"
                    // Shrinks (and elides) before the reading does; never wider than the widest label.
                    Layout.fillWidth: true
                    Layout.preferredWidth: root.kindsWidth
                    Layout.maximumWidth: root.kindsWidth
                    Layout.minimumWidth: 0
                    Layout.alignment: Qt.AlignVCenter
                }
                Item {
                    implicitHeight: Theme.tagHeight
                    Layout.preferredWidth: root.roleWidth
                    Layout.minimumWidth: root.roleWidth
                    Layout.alignment: Qt.AlignVCenter

                    AppTag {
                        id: roleTag

                        objectName: "channelRole"
                        visible: line.bound !== undefined && line.bound !== null
                        text: line.bound ? BenchWords.roleName(line.bound) : ""
                        tone: "neutral"
                    }
                }
                Item {
                    id: readingCell

                    implicitHeight: reading.implicitHeight
                    Layout.fillWidth: true
                    Layout.minimumWidth: line.readingFloor
                    Layout.alignment: Qt.AlignVCenter

                    // What each start of the readings would measure, to count how many fit.
                    Item {
                        visible: false

                        Repeater {
                            id: fits

                            // A count, not the array: a new reading changes the texts and keeps the labels.
                            model: line.prefixes.length

                            AppLabel {
                                required property int index

                                objectName: "readingFit"
                                text: line.prefixes[index] ?? ""
                            }
                        }
                    }
                    AppLabel {
                        id: reading

                        objectName: line.kept ? "keptLine" : "channelReading"
                        anchors.right: parent.right
                        anchors.verticalCenter: parent.verticalCenter
                        text: line.kept ? BenchWords.keptText(line.kept) : line.fitting > 0 ? line.prefixes[line.fitting - 1] : ""
                        color: line.kept ? Theme.warning : Theme.textSecondary
                        horizontalAlignment: Text.AlignRight
                    }
                    HoverHandler {
                        id: readingHover
                    }
                    AppToolTip {
                        id: readingTip
                        objectName: "channelReadingTip"
                        text: line.parts.join("\n")
                        visible: readingHover.hovered && !line.kept && line.fitting < line.parts.length
                    }
                }
                Item {
                    implicitHeight: zeroKept.implicitHeight
                    Layout.preferredWidth: root.actionWidth
                    Layout.minimumWidth: root.actionWidth
                    Layout.alignment: Qt.AlignVCenter

                    AppButton {
                        id: zeroKept

                        objectName: "zeroKept"
                        visible: !!line.kept && !line.bound.keepOnly // a kind that only holds has no way back to zero
                        text: qsTr("Zero")
                        small: true
                        enabled: !root.locked && !Bench.zeroing
                        Accessible.name: qsTr("Zero %1").arg(line.bound ? BenchWords.roleName(line.bound) : line.value)
                        onClicked: Bench.stop(line.bound.name)
                    }
                }
            }
        }
    }
}
