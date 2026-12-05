pragma ComponentBehavior: Bound
import QtQuick
import NanoApp.Theme

// Measures tick labels: `widest` is the width of the widest of `labels` (`{label}` entries, a
// feed's ticks) as an axis draws them. Nothing shows.
Item {
    id: root

    property var labels: []
    property var widths: []
    readonly property real widest: Math.ceil(Math.max(0, ...widths))

    visible: false

    function measure() {
        const found = []
        for (let i = 0; i < probes.count; i++)
            found.push(probes.itemAt(i)?.implicitWidth ?? 0)
        widths = found
    }

    Repeater {
        id: probes
        model: root.labels
        onItemAdded: root.measure()
        onItemRemoved: root.measure()

        Text {
            required property var modelData
            text: modelData.label
            font.family: Theme.fontFamily
            font.pixelSize: Theme.textCaps
            font.features: Theme.tabularDigits
            onImplicitWidthChanged: root.measure()
        }
    }
}
