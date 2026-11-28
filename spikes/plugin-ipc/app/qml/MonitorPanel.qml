pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

// Instruments and channels generated from bridge.monitor. The delegate structure is
// rebuilt only when the set of instruments/channels changes; values update by binding.
Pane {
    id: root

    required property var bridge
    property var layout: []

    function fmt(instrument, channel, key, digits, unit) {
        const inst = bridge.monitor[instrument];
        const ch = inst ? inst[channel] : undefined;
        if (!ch || typeof ch[key] !== "number")
            return "-";
        return `${ch[key].toExponential(digits)} ${unit}`;
    }

    function rebuild() {
        const next = Object.keys(bridge.monitor).sort().map(name => ({
                    name: name,
                    channels: Object.keys(bridge.monitor[name]).sort()
                }));
        if (JSON.stringify(next) !== JSON.stringify(layout))
            layout = next;
    }

    Connections {
        target: root.bridge

        function onMonitorChanged() {
            root.rebuild();
        }
    }

    ColumnLayout {
        anchors.fill: parent

        Label {
            text: "Monitor"
            font.bold: true
        }
        Repeater {
            model: root.layout

            delegate: ColumnLayout {
                id: inst

                required property var modelData

                Layout.fillWidth: true

                Label {
                    text: inst.modelData.name
                    opacity: 0.7
                }
                Repeater {
                    model: inst.modelData.channels

                    delegate: RowLayout {
                        id: chan

                        required property string modelData

                        Layout.fillWidth: true

                        Label {
                            text: chan.modelData
                            Layout.preferredWidth: 30
                        }
                        Label {
                            text: root.fmt(inst.modelData.name, chan.modelData, "voltage", 4, "V")
                            font.family: "monospace"
                            Layout.fillWidth: true
                        }
                        Label {
                            text: root.fmt(inst.modelData.name, chan.modelData, "current", 3, "A")
                            font.family: "monospace"
                        }
                    }
                }
            }
        }
    }
}
