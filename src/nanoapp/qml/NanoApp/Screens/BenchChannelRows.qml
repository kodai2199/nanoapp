pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Layouts
import NanoApp.Theme
import NanoApp.Controls
import NanoApp.Bridge

// The channels of one instrument, as rows inside its card: the channel, the kinds it plays (as the driver words
// them), the role using it, what it reads or holds, and Zero for a channel a run left held. The columns line up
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

    function widest(name: string): real {
        let found = 0
        for (let i = 0; widthsRevision >= 0 && i < rowRepeater.count; i++)
            found = Math.max(found, rowRepeater.itemAt(i)?.[name] ?? 0)
        return found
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

            required property var modelData
            required property int index
            readonly property string value: root.instrument.name + ":" + modelData.name
            readonly property var bound: Bench.roles.find(entry => entry.channel === line.value)
            readonly property var held: line.bound && line.bound.held ? line.bound.held : null
            readonly property var parts: line.bound ? BenchWords.readingsSi(line.bound.readingsSi) : []
            // The longest start of the readings that fits the column, whole readings only; the rest in the tooltip.
            readonly property var prefixes: line.parts.map((item, at) => line.parts.slice(0, at + 1).join(" · "))
            readonly property int fitting: {
                let count = 0
                for (let i = 0; line.widthsReady && i < fits.count; i++) {
                    if ((fits.itemAt(i) as AppLabel).implicitWidth <= readingCell.width)
                        count = i + 1
                }
                return Math.max(count, line.parts.length > 0 ? 1 : 0)
            }
            readonly property bool widthsReady: fits.count === line.prefixes.length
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
                    Layout.alignment: Qt.AlignVCenter
                }
                AppLabel {
                    id: kinds

                    objectName: "channelKinds"
                    text: BenchWords.kindsText(line.modelData)
                    role: "detail"
                    Layout.preferredWidth: root.kindsWidth
                    Layout.alignment: Qt.AlignVCenter
                }
                Item {
                    implicitHeight: Theme.tagHeight
                    Layout.preferredWidth: root.roleWidth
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
                    Layout.minimumWidth: 0
                    Layout.alignment: Qt.AlignVCenter

                    // What each start of the readings would measure, to count how many fit.
                    Item {
                        visible: false

                        Repeater {
                            id: fits

                            model: line.prefixes

                            AppLabel {
                                required property string modelData

                                text: modelData
                            }
                        }
                    }
                    AppLabel {
                        id: reading

                        objectName: line.held ? "heldLine" : "channelReading"
                        anchors.right: parent.right
                        anchors.verticalCenter: parent.verticalCenter
                        text: line.held ? BenchWords.heldText(line.held) : line.fitting > 0 ? line.prefixes[line.fitting - 1] : ""
                        color: line.held ? Theme.warning : Theme.textSecondary
                        horizontalAlignment: Text.AlignRight
                    }
                    HoverHandler {
                        id: readingHover
                    }
                    AppToolTip {
                        objectName: "channelReadingTip"
                        text: line.parts.join("\n")
                        visible: readingHover.hovered && !line.held && line.fitting < line.parts.length
                    }
                }
                Item {
                    implicitHeight: zeroHeld.implicitHeight
                    Layout.preferredWidth: root.actionWidth
                    Layout.alignment: Qt.AlignVCenter

                    AppButton {
                        id: zeroHeld

                        objectName: "zeroHeld"
                        visible: !!line.held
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
